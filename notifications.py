import smtplib
from email.message import EmailMessage

from twilio.base.exceptions import TwilioRestException
from twilio.rest import Client as TwilioClient

from config import Config


class NotificationError(Exception):
    pass


def send_otp_sms(phone, code):
    if not Config.has_sms:
        raise NotificationError("SMS delivery is not configured.")
    try:
        client = TwilioClient(Config.TWILIO_ACCOUNT_SID, Config.TWILIO_AUTH_TOKEN)
        client.messages.create(
            to=phone,
            from_=Config.TWILIO_FROM_NUMBER,
            body=f"Your Machassan verification code is {code}.",
        )
    except TwilioRestException as exc:
        raise NotificationError(f"Failed to send OTP SMS: {exc}") from exc
    except Exception as exc:
        raise NotificationError(f"Failed to send OTP SMS: {exc}") from exc


def send_otp_email(email, code):
    if not Config.has_email:
        raise NotificationError("Email delivery is not configured.")
    message = EmailMessage()
    message["Subject"] = "Your Machassan verification code"
    message["From"] = Config.SMTP_FROM_EMAIL
    message["To"] = email
    message.set_content(f"Your Machassan verification code is {code}.")
    try:
        with smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT) as server:
            server.starttls()
            server.login(Config.SMTP_USERNAME, Config.SMTP_PASSWORD)
            server.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise NotificationError(f"Failed to send OTP email: {exc}") from exc


def send_order_confirmation_sms(phone, order):
    if not Config.has_sms:
        raise NotificationError("SMS delivery is not configured.")
    try:
        client = TwilioClient(Config.TWILIO_ACCOUNT_SID, Config.TWILIO_AUTH_TOKEN)
        client.messages.create(
            to=phone,
            from_=Config.TWILIO_FROM_NUMBER,
            body=f"Machassan order {order.order_number} confirmed! Total: ${order.total}.",
        )
    except TwilioRestException as exc:
        raise NotificationError(f"Failed to send order confirmation SMS: {exc}") from exc
    except Exception as exc:
        raise NotificationError(f"Failed to send order confirmation SMS: {exc}") from exc


def send_order_confirmation_email(email, order):
    if not Config.has_email:
        raise NotificationError("Email delivery is not configured.")
    message = EmailMessage()
    message["Subject"] = f"Machassan order {order.order_number} confirmed"
    message["From"] = Config.SMTP_FROM_EMAIL
    message["To"] = email
    message.set_content(
        f"Thanks for your order! Order {order.order_number} is confirmed. Total: ${order.total}."
    )
    try:
        with smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT) as server:
            server.starttls()
            server.login(Config.SMTP_USERNAME, Config.SMTP_PASSWORD)
            server.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise NotificationError(f"Failed to send order confirmation email: {exc}") from exc
