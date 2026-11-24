"""
Celery tasks for async operations:
- Order confirmation emails
- Push notifications (Expo)
- Order receipt generation
"""

import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3)
def send_order_confirmation_email(self, order_id):
    """Send order confirmation email to customer."""
    from apps.orders.models import Order

    try:
        order = Order.objects.select_related("customer").get(id=order_id)
        send_mail(
            subject=f"Order Confirmed — #{order.order_number}",
            message=(
                f"Hi!\n\n"
                f"Your order #{order.order_number} has been confirmed.\n"
                f"Total: PKR {order.total}\n"
                f"Estimated delivery: {order.estimated_delivery or 'TBD'}\n\n"
                f"Thank you for your order!"
            ),
            from_email=settings.DEFAULT_FROM_EMAIL if hasattr(settings, "DEFAULT_FROM_EMAIL") else None,
            recipient_list=[order.customer.email],
            fail_silently=False,
        )
        logger.info(f"Confirmation email sent for order {order.order_number}")
    except Exception as exc:
        logger.error(f"Failed to send email for order {order_id}: {exc}")
        raise self.retry(exc=exc, countdown=60)


@shared_task(bind=True, max_retries=3)
def send_push_notification(self, user_id, title, body, data=None):
    """
    Send push notification via Expo Push API to all active device tokens.
    """
    import requests

    from apps.accounts.models import DevicePushToken

    try:
        tokens = list(
            DevicePushToken.objects.filter(
                user_id=user_id,
                is_active=True,
                provider=DevicePushToken.Provider.EXPO,
            ).values_list("token", flat=True)
        )
        if not tokens:
            logger.warning(f"No push token for user {user_id}")
            return

        messages = [
            {
                "to": token,
                "title": title,
                "body": body,
                "data": data or {},
                "sound": "default",
            }
            for token in tokens
        ]
        response = requests.post(
            "https://exp.host/--/api/v2/push/send",
            json=messages if len(messages) > 1 else messages[0],
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=10,
        )
        # Deactivate clearly invalid Expo tokens
        try:
            payload = response.json()
            results = payload.get("data")
            if isinstance(results, dict):
                results = [results]
            if isinstance(results, list):
                for token, result in zip(tokens, results):
                    if not isinstance(result, dict):
                        continue
                    err = (result.get("details") or {}).get("error") or result.get(
                        "message", ""
                    )
                    if result.get("status") == "error" and (
                        "DeviceNotRegistered" in str(err)
                        or "InvalidCredentials" in str(err)
                    ):
                        DevicePushToken.objects.filter(
                            user_id=user_id, token=token
                        ).update(is_active=False)
        except Exception:
            pass

        logger.info(
            f"Push notification sent to user {user_id}: "
            f"{response.status_code} ({len(tokens)} device(s))"
        )
    except Exception as exc:
        logger.error(f"Failed to send push notification to user {user_id}: {exc}")
        raise self.retry(exc=exc, countdown=30)


@shared_task
def send_order_status_notification(order_id, new_status):
    """Send push notification when order status changes."""
    from apps.orders.models import Order

    status_messages = {
        Order.Status.CONFIRMED: "Your order has been confirmed!",
        Order.Status.PREPARING: "Your order is being prepared!",
        Order.Status.READY: "Your order is ready!",
        Order.Status.OUT_FOR_DELIVERY: "Your order is on the way!",
        Order.Status.DELIVERED: "Your order has been delivered! Enjoy!",
        Order.Status.CANCELLED: "Your order has been cancelled.",
    }

    try:
        order = Order.objects.get(id=order_id)
        message = status_messages.get(new_status, f"Order status updated: {new_status}")

        send_push_notification.delay(
            user_id=order.customer_id,
            title=f"Order #{order.order_number}",
            body=message,
            data={"order_id": order.id, "status": new_status},
        )
    except Order.DoesNotExist:
        logger.error(f"Order {order_id} not found for notification")
