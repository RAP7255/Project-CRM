# Phase 9: Notifications and Reminders

- `GET /api/v1/notifications` lists the authenticated user's in-app notifications.
- `POST /api/v1/notifications/{id}/read` marks a notification as read.
- `GET /api/v1/notifications/reminders/due` returns incomplete activities whose due dates have passed.
