from django.contrib import admin
from .models import Booking, BookingStatusHistory, NoShowReport

admin.site.register(Booking)
admin.site.register(BookingStatusHistory)
admin.site.register(NoShowReport)
