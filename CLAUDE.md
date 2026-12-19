# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

NauticaPass-Core is a Django REST Framework API for a maritime/passenger transport system. The project manages vessels, passages (routes), tickets, and user accounts with role-based permissions.

## Tech Stack

- **Backend:** Django 5.x + Django REST Framework
- **Database:** PostgreSQL (configured in `core/settings.py`)
- **Authentication:** JWT (djangorestframework-simplejwt)
- **Filtering:** django-filter
- **Testing:** pytest + pytest-django + coverage

## Architecture

### Apps Structure

The project follows Django's multi-app architecture with 4 main apps:

1. **`account/`** - User authentication and account management
   - `models.py`: `Account` model (extends Django's AbstractUser)
   - `viewsets.py`: `AccountViewSet` - CRUD operations for accounts
   - `serializers.py`: `AccountSerializer` with password hashing
   - `filter.py`: `AccountFilter` for searching by name/email/cpf

2. **`vessel/`** - Vessel (boat/ship) management
   - `models.py`: `Vessel` model with capacity and navigation type
   - `viewsets.py`: `VesselViewSet` - owners can manage their vessels
   - `serializers.py`: `VesselSerializer` with capacity validation
   - `filter.py`: `VesselFilter` for searching vessels

3. **`passage/`** - Route/schedule management
   - `models.py`: `Passage` (routes with origin/destination/times) and `City`
   - `viewsets.py`: `PassageViewSet` - public read of available passages; only vessel owners can write
   - `serializers.py`: `PassageSerializer` validates vessel ownership
   - Routes are tied to specific vessels and show available seats

4. **`ticket/`** - Ticket booking system
   - `models.py`: `Ticket` model linking accounts to passages
   - `views.py`: `TicketListView` - list view for tickets
   - Connects users (`Account`) to passages (`Passage`)

### Core Module

- **`core/settings.py`** - Main Django configuration
  - JWT authentication configured with 15min access token, 7d refresh token
  - Custom `Account` model as `AUTH_USER_MODEL`
  - Installed apps: account, vessel, passage, ticket, rest_framework, django_filters

- **`core/permissions.py`** - Custom permission classes:
  - `IsOwnerOrReadOnly`: Authenticated users can read; owners can edit/delete
  - `IsOwnerOnly`: Full read/write restricted to owner only (not currently used)
  - `PublicReadOnly`: Public read access, owner can modify

- **`core/urls.py`** - Main router configuration
  - Registers all ViewSets via `DefaultRouter`
  - Endpoints: `/api/accounts/`, `/api/vessels/`, `/api/passage/`, `/api/tickets/`
  - JWT tokens: `/api/token/`, `/api/token/refresh/`

## Key Commands

### Development Server
```bash
python manage.py runserver
```

### Database Migrations
```bash
python manage.py makemigrations
python manage.py migrate
```

### Testing
```bash
# Run all tests
pytest

# Run tests with coverage
pytest --cov=.

# Run a specific test file
pytest account/tests/test_models.py

# Run a specific test
pytest account/tests/test_models.py::TestAccount::test_account_str
```

### Creating Superuser
```bash
python manage.py createsuperuser
```

## API Endpoints

| Resource | Methods | Permissions |
|----------|---------|-------------|
| `/api/accounts/` | GET, POST, PUT, PATCH, DELETE | Create: public; Others: authenticated, own account only (admins can list/read all); writes owner-only |
| `/api/vessels/` | GET, POST, PUT, PATCH, DELETE | Read: public; Writes: authenticated + owner-only |
| `/api/passage/` | GET, POST, PUT, PATCH, DELETE | Read: public (available only, plus own for owners); Writes: authenticated + vessel owner |
| `/api/ticket/` | GET, POST | Authenticated + owner-only (no PUT/PATCH/DELETE) |
| `/api/ticket/{id}/cancel/` | POST | Authenticated + ticket owner |
| `/api/ticket/payment-webhook/` | POST | HMAC signature (`PAYMENT_WEBHOOK_SECRET`) |
| `/api/token/` | POST | Public |
| `/api/token/refresh/` | POST | Public |

## Data Models Relationships

```
Account (User)
  ├── Vessel (owner: FK to Account)
  │     └── Passage (vessel: FK to Vessel)
  │           └── Ticket (passage: FK to Passage, account: FK to Account)
```

## Permission Flow

1. **AccountViewSet**: Public registration; users only access their own account (others return 404); admins (`is_staff`) can list/read all; only owners can modify/delete
2. **VesselViewSet**: Public read; authenticated owners can create/modify/delete
3. **PassageViewSet**: Public read of available passages (future, with seats, active); only the vessel owner can create/modify/delete
4. **TicketViewSet**: Users only see their own tickets; `status` and `price_paid` are server-controlled (changed only by cancel and the payment webhook)

## Testing Structure

Tests are located in each app's `tests/` directory:
- `account/tests/` - Account model and serializer tests
- `vessel/tests/` - Vessel model and validation tests
- `passage/tests/` - Passage logic and permission tests
- `ticket/tests/` - Ticket booking tests

Key test utilities and fixtures are in `conftest.py` at root level.

## Common Development Patterns

### Creating a new ViewSet
```python
class MyViewSet(viewsets.ModelViewSet):
    queryset = MyModel.objects.all()
    serializer_class = MySerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = MyFilter

    def get_permissions(self):
        if self.action == "create":
            return [AllowAny()]
        return [IsAuthenticated()]
```

### Creating a new Filter
```python
class MyFilter(django_filters.FilterSet):
    name = django_filters.CharFilter(field_name='name', lookup_expr='icontains')

    class Meta:
        model = MyModel
        fields = ['name']
```

### Serializer with ownership validation
```python
def validate_vessel(self, value):
    request = self.context.get('request')
    if value.owner != request.user:
        raise serializers.ValidationError("You must own the vessel.")
    return value
```
