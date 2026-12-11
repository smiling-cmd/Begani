from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from .otp import is_unverified_student
from .models import User, StudentProfile
from .validators import UNIVERSITY_EMAIL_ERROR, is_university_email
import uuid
import re

class UserRegistrationSerializer(serializers.ModelSerializer):
    # Declared by hand so an unconfirmed address can sign up again (the model's unique check would refuse it).
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    full_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default='')

    class Meta:
        model = User
        fields = ('full_name', 'email', 'password', 'phone')

    def validate_email(self, value):
        # Normalize the full address before checking for an existing account.
        email = value.strip().lower()
        if not is_university_email(email):
            raise serializers.ValidationError(UNIVERSITY_EMAIL_ERROR)
        existing = User.objects.filter(email__iexact=email).first()
        if existing is not None and not is_unverified_student(existing):
            raise serializers.ValidationError("An account with this email already exists.")
        # Someone who never confirmed this address may try again: it gets a new password and code.
        self.unverified_user = existing
        return email

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        # Accounts stay switched off until the emailed code is entered.
        user = getattr(self, 'unverified_user', None)
        if user is not None:
            user.set_password(validated_data['password'])
            user.full_name = validated_data['full_name']
            user.phone = validated_data.get('phone', '')
            user.save(update_fields=['password', 'full_name', 'phone'])
            return user
        user = User.objects.create_user(
            email=validated_data['email'],
            password=validated_data['password'],
            full_name=validated_data['full_name'],
            phone=validated_data.get('phone', ''),
            role=User.Role.STUDENT,
            is_active=False,
        )
        StudentProfile.objects.create(user=user, alias=f"Student_{str(uuid.uuid4())[:6]}")
        return user

class UserProfileSerializer(serializers.ModelSerializer):
    alias = serializers.CharField(required=False, max_length=50, write_only=True)
    class_group = serializers.CharField(source='student_profile.class_group.name', read_only=True)
    full_name = serializers.CharField(max_length=150, required=False, allow_blank=False)
    photo = serializers.SerializerMethodField()
    photo_upload = serializers.ImageField(required=False, write_only=True)
    therapist_type = serializers.SerializerMethodField()
    has_earnings = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ('id', 'email', 'role', 'phone', 'full_name', 'alias', 'class_group', 'photo', 'photo_upload', 'therapist_type', 'has_earnings')
        read_only_fields = ('id', 'email', 'role', 'therapist_type', 'has_earnings')

    def get_therapist_type(self, instance):
        # 'school_counsellor' (free sessions) or 'private'; None for students and admins.
        profile = getattr(instance, 'therapist_profile', None)
        return profile.type if profile else None

    def get_has_earnings(self, instance):
        profile = getattr(instance, 'therapist_profile', None)
        return bool(profile and profile.type != profile.Type.SCHOOL)

    def get_photo(self, instance):
        if instance.role == User.Role.STUDENT:
            profile = getattr(instance, 'student_profile', None)
            photo = profile.photo if profile else None
        elif instance.role == User.Role.THERAPIST:
            profile = getattr(instance, 'therapist_profile', None)
            photo = profile.profile_image if profile else None
        else:
            photo = instance.profile_photo

        if not photo:
            return None
        photo_url = photo.url
        request = self.context.get('request')
        return request.build_absolute_uri(photo_url) if request else photo_url

    def validate_photo_upload(self, value):
        if value.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Profile photos must be 5 MB or smaller.")
        instance = self.instance
        if instance is None:
            return value
        if instance.role == User.Role.STUDENT and not hasattr(instance, 'student_profile'):
            raise serializers.ValidationError("Student profile not found.")
        if instance.role == User.Role.THERAPIST and not hasattr(instance, 'therapist_profile'):
            raise serializers.ValidationError("Therapist profile not found.")
        return value

    def validate_alias(self, value):
        alias = value.strip()
        if self.instance is None or self.instance.role != User.Role.STUDENT:
            raise serializers.ValidationError("Only students can change their public alias.")
        if not alias:
            raise serializers.ValidationError("Alias cannot be blank.")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", alias):
            raise serializers.ValidationError(
                "Use letters, numbers, periods, underscores, or hyphens; start with a letter or number."
            )

        profile = StudentProfile.objects.filter(user=self.instance).first()
        if not profile:
            raise serializers.ValidationError("Student profile not found.")
        if StudentProfile.objects.filter(alias__iexact=alias).exclude(pk=profile.pk).exists():
            raise serializers.ValidationError("That alias is already in use.")
        return alias

    def to_representation(self, instance):
        data = super().to_representation(instance)
        profile = StudentProfile.objects.filter(user=instance).first()
        data['alias'] = profile.alias if profile else None
        return data

    def update(self, instance, validated_data):
        alias = validated_data.pop('alias', None)
        photo_upload = validated_data.pop('photo_upload', None)
        instance = super().update(instance, validated_data)
        if alias is not None:
            profile = StudentProfile.objects.get(user=instance)
            profile.alias = alias
            profile.save(update_fields=['alias'])
        if photo_upload is not None:
            if instance.role == User.Role.STUDENT:
                profile = instance.student_profile
                profile.photo = photo_upload
                profile.save(update_fields=['photo'])
            elif instance.role == User.Role.THERAPIST:
                profile = instance.therapist_profile
                profile.profile_image = photo_upload
                profile.save(update_fields=['profile_image'])
            else:
                instance.profile_photo = photo_upload
                instance.save(update_fields=['profile_photo'])
        return instance