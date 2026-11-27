# Phase 4: Contacts and Companies

The API now supports create, read, list, and update workflows for both companies and contacts.

- `GET`, `POST`, `GET /{id}`, and `PATCH /{id}` are available at `/api/v1/companies`.
- The corresponding contact routes are available at `/api/v1/contacts`.
- Contacts are ownership-scoped for sales representatives; managers and admins can access all contacts.
- Company existence is validated when associating a contact.
