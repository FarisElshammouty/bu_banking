"""
Views for authentication, registration, and user management.
"""
from django.contrib.auth import get_user_model
from rest_framework import generics, status, permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework_simplejwt.tokens import RefreshToken
from drf_spectacular.utils import extend_schema, extend_schema_view

from .serializers import (
    CustomTokenObtainPairSerializer,
    RegisterSerializer,
    UserSerializer,
    UserUpdateSerializer,
    AdminUserSerializer,
)
from .permissions import IsBankAdmin

User = get_user_model()


# ──────────────────────────────────────────────
# Authentication Views
# ──────────────────────────────────────────────

@extend_schema(tags=['Auth'])
class CustomTokenObtainPairView(TokenObtainPairView):
    """Login endpoint. Returns access and refresh tokens with role info."""
    serializer_class = CustomTokenObtainPairSerializer


@extend_schema(tags=['Auth'])
class CustomTokenRefreshView(TokenRefreshView):
    """Refresh an expired access token using a valid refresh token."""
    pass


@extend_schema(tags=['Auth'])
class RegisterView(generics.CreateAPIView):
    """Register a new customer account."""
    queryset = User.objects.all()
    permission_classes = [permissions.AllowAny]
    serializer_class = RegisterSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        # Generate tokens for immediate login
        refresh = RefreshToken.for_user(user)
        CustomTokenObtainPairSerializer.get_token(user)

        return Response({
            'user': UserSerializer(user).data,
            'tokens': {
                'refresh': str(refresh),
                'access': str(refresh.access_token),
            },
            'message': 'Registration successful.',
        }, status=status.HTTP_201_CREATED)


@extend_schema(tags=['Auth'])
class LogoutView(APIView):
    """Blacklist the refresh token to log out."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        try:
            refresh_token = request.data.get('refresh')
            if not refresh_token:
                return Response(
                    {'error': 'Refresh token is required.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            token = RefreshToken(refresh_token)
            token.blacklist()
            return Response(
                {'message': 'Logged out successfully.'},
                status=status.HTTP_200_OK
            )
        except Exception:
            return Response(
                {'error': 'Invalid token.'},
                status=status.HTTP_400_BAD_REQUEST
            )


# ──────────────────────────────────────────────
# User Profile Views
# ──────────────────────────────────────────────

@extend_schema(tags=['Users'])
class UserProfileView(generics.RetrieveUpdateAPIView):
    """Get or update the current user's profile."""
    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method in ('PUT', 'PATCH'):
            return UserUpdateSerializer
        return UserSerializer

    def get_object(self):
        return self.request.user


# ──────────────────────────────────────────────
# Admin User Management Views
# ──────────────────────────────────────────────

@extend_schema_view(
    get=extend_schema(tags=['Users'], description='List all users (Admin only)'),
)
class AdminUserListView(generics.ListAPIView):
    """List all users. Admin only."""
    queryset = User.objects.all()
    serializer_class = AdminUserSerializer
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]
    filterset_fields = ['role', 'is_active', 'is_verified']
    search_fields = ['email', 'first_name', 'last_name', 'username']
    ordering_fields = ['created_at', 'email', 'role']


@extend_schema(tags=['Users'])
class AdminUserDetailView(generics.RetrieveUpdateAPIView):
    """View or update any user. Admin only."""
    queryset = User.objects.all()
    serializer_class = AdminUserSerializer
    permission_classes = [permissions.IsAuthenticated, IsBankAdmin]
    lookup_field = 'pk'
