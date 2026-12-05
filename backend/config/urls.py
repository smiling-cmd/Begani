from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include
from accounts.views import CustomTokenObtainPairView
from rest_framework_simplejwt.views import TokenRefreshView

urlpatterns = [
    path('admin/', admin.site.urls),

    path('api/auth/', include('accounts.urls')),

    path('api/token/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),

    path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),

    path('api/wellbeing/', include('wellbeing.urls')),

    path('api/tua/', include('tua.urls')),
    
    path('api/counsellors/', include('counsellors.urls')),

    path('api/bookings/', include('bookings.urls')),

    path('api/resources/', include('resources.urls')),

    path('api/activities/', include('activities.urls')),
    
    path('api/messaging/', include('messaging.urls')),

    path('api/notifications/', include('notifications.urls')),

    path('api/payments/', include('payments.urls')),
    path('api/administration/', include('administration.urls')),
    path('api/admin/', include('administration.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
