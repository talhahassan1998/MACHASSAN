import smtplib
from email.message import EmailMessage

from twilio.base.exceptions import TwilioRestException
from twilio.rest import Client as TwilioClient

from config import Config


class NotificationError(Exception):
    pass


BRAND_RED = "#d21f27"
BRAND_DARK = "#1c1b1f"


def _money(value):
    return f"{float(value):.2f}"


def _send_email(to, subject, plain_body, html_body):
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"Machassan <{Config.SMTP_FROM_EMAIL}>"
    message["To"] = to
    message.set_content(plain_body)
    message.add_alternative(html_body, subtype="html")
    with smtplib.SMTP(Config.SMTP_HOST, Config.SMTP_PORT) as server:
        server.starttls()
        server.login(Config.SMTP_USERNAME, Config.SMTP_PASSWORD)
        server.send_message(message)


def _email_shell(preheader, body_html):
    return f"""\
<!DOCTYPE html>
<html>
  <body style="margin:0;padding:0;background-color:#f4f4f5;font-family:Arial,Helvetica,sans-serif;">
    <span style="display:none;font-size:1px;color:#f4f4f5;line-height:1px;max-height:0;max-width:0;opacity:0;overflow:hidden;">
      {preheader}
    </span>
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#f4f4f5;padding:32px 16px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:480px;background-color:#ffffff;border-radius:16px;overflow:hidden;">
            <tr>
              <td style="background-color:{BRAND_DARK};padding:24px 32px;">
                <span style="color:#ffffff;font-size:20px;font-weight:bold;letter-spacing:0.5px;">Machassan</span>
              </td>
            </tr>
            <tr>
              <td style="padding:32px;">
                {body_html}
              </td>
            </tr>
            <tr>
              <td style="padding:20px 32px;background-color:#f4f4f5;text-align:center;">
                <span style="color:#8a8a8e;font-size:12px;">Machassan &mdash; Bold flavor, modern craft.</span>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>
"""


def send_otp_sms(phone, code):
    if not Config.has_sms:
        raise NotificationError("SMS delivery is not configured.")
    try:
        client = TwilioClient(Config.TWILIO_ACCOUNT_SID, Config.TWILIO_AUTH_TOKEN)
        client.messages.create(
            to=phone,
            from_=Config.TWILIO_FROM_NUMBER,
            body=(
                f"Machassan: Your one-time verification code is {code}. "
                f"It expires in {Config.OTP_TTL_MINUTES} minutes. Never share this code with anyone."
            ),
        )
    except TwilioRestException as exc:
        raise NotificationError(f"Failed to send OTP SMS: {exc}") from exc
    except Exception as exc:
        raise NotificationError(f"Failed to send OTP SMS: {exc}") from exc


def send_otp_email(email, code):
    if not Config.has_email:
        raise NotificationError("Email delivery is not configured.")

    plain_body = (
        "Welcome to Machassan!\n\n"
        f"Your one-time verification code is: {code}\n\n"
        f"This code expires in {Config.OTP_TTL_MINUTES} minutes and can only be used once.\n\n"
        "For your security, never share this code with anyone, including anyone claiming "
        "to be from Machassan. Our team will never ask you for your verification code.\n\n"
        "If you didn't request this code, you can safely ignore this email."
    )

    body_html = f"""\
      <h1 style="margin:0 0 8px 0;color:{BRAND_DARK};font-size:22px;">Welcome to Machassan!</h1>
      <p style="margin:0 0 24px 0;color:#555555;font-size:15px;line-height:1.5;">
        Use the code below to verify your account and finish signing in.
      </p>
      <div style="background-color:#f9f2f2;border:1px solid #f0d9da;border-radius:12px;padding:20px;text-align:center;margin-bottom:24px;">
        <span style="display:block;color:#8a8a8e;font-size:12px;letter-spacing:1px;text-transform:uppercase;margin-bottom:8px;">
          Your verification code
        </span>
        <span style="display:block;color:{BRAND_RED};font-size:34px;font-weight:bold;letter-spacing:8px;">
          {code}
        </span>
      </div>
      <p style="margin:0 0 20px 0;color:#555555;font-size:14px;line-height:1.5;">
        This is a <strong>one-time code</strong> and expires in <strong>{Config.OTP_TTL_MINUTES} minutes</strong>.
      </p>
      <div style="background-color:#fff8e6;border:1px solid #f5e2a8;border-radius:10px;padding:14px 16px;">
        <p style="margin:0;color:#8a6d1a;font-size:13px;line-height:1.5;">
          <strong>Do not share this code with anyone.</strong> Machassan will never call, text,
          or email you asking for this code. If someone asks you for it, it's a scam.
        </p>
      </div>
      <p style="margin:24px 0 0 0;color:#8a8a8e;font-size:12px;line-height:1.5;">
        Didn't request this code? You can safely ignore this email.
      </p>
    """

    try:
        _send_email(
            email,
            "Your Machassan verification code",
            plain_body,
            _email_shell(f"Your Machassan verification code is {code}", body_html),
        )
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
            body=f"Machassan order {order.order_number} confirmed! Total: Rs {_money(order.total)}.",
        )
    except TwilioRestException as exc:
        raise NotificationError(f"Failed to send order confirmation SMS: {exc}") from exc
    except Exception as exc:
        raise NotificationError(f"Failed to send order confirmation SMS: {exc}") from exc


def send_order_confirmation_email(email, order):
    if not Config.has_email:
        raise NotificationError("Email delivery is not configured.")

    items_plain = "\n".join(
        f"  {item.qty} x {item.product_name} - Rs {_money(float(item.unit_price) * item.qty)}"
        for item in order.items
    )
    plain_body = (
        f"Thanks for ordering with Machassan, {order.delivery_name}!\n\n"
        f"Order {order.order_number} is confirmed and on its way.\n\n"
        f"Items:\n{items_plain}\n\n"
        f"Subtotal: Rs {_money(order.subtotal)}\n"
        f"Delivery fee: Rs {_money(order.delivery_fee)}\n"
        f"Tax: Rs {_money(order.tax)}\n"
        f"Total: Rs {_money(order.total)}\n\n"
        f"Delivering to: {order.delivery_address}\n"
        f"Payment method: {order.payment_method}\n\n"
        "We'll let you know as your order makes its way to you."
    )

    items_rows_html = "".join(
        f"""
        <tr>
          <td style="padding:10px 0;color:{BRAND_DARK};font-size:14px;border-bottom:1px solid #eeeeee;">
            {item.qty} &times; {item.product_name}
          </td>
          <td style="padding:10px 0;color:{BRAND_DARK};font-size:14px;border-bottom:1px solid #eeeeee;text-align:right;">
            Rs {_money(float(item.unit_price) * item.qty)}
          </td>
        </tr>"""
        for item in order.items
    )

    body_html = f"""\
      <h1 style="margin:0 0 8px 0;color:{BRAND_DARK};font-size:22px;">Thanks for your order, {order.delivery_name}!</h1>
      <p style="margin:0 0 20px 0;color:#555555;font-size:15px;line-height:1.5;">
        Your Machassan order is confirmed and being prepared.
      </p>
      <div style="background-color:#f9f2f2;border:1px solid #f0d9da;border-radius:10px;padding:14px 18px;margin-bottom:24px;">
        <span style="color:#8a8a8e;font-size:12px;letter-spacing:0.5px;text-transform:uppercase;">Order number</span>
        <span style="display:block;color:{BRAND_RED};font-size:20px;font-weight:bold;">{order.order_number}</span>
      </div>
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-bottom:16px;">
        {items_rows_html}
      </table>
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-bottom:24px;">
        <tr>
          <td style="padding:4px 0;color:#555555;font-size:13px;">Subtotal</td>
          <td style="padding:4px 0;color:#555555;font-size:13px;text-align:right;">Rs {_money(order.subtotal)}</td>
        </tr>
        <tr>
          <td style="padding:4px 0;color:#555555;font-size:13px;">Delivery fee</td>
          <td style="padding:4px 0;color:#555555;font-size:13px;text-align:right;">Rs {_money(order.delivery_fee)}</td>
        </tr>
        <tr>
          <td style="padding:4px 0;color:#555555;font-size:13px;">Tax</td>
          <td style="padding:4px 0;color:#555555;font-size:13px;text-align:right;">Rs {_money(order.tax)}</td>
        </tr>
        <tr>
          <td style="padding:10px 0 0 0;color:{BRAND_DARK};font-size:16px;font-weight:bold;border-top:1px solid #eeeeee;">Total</td>
          <td style="padding:10px 0 0 0;color:{BRAND_DARK};font-size:16px;font-weight:bold;text-align:right;border-top:1px solid #eeeeee;">Rs {_money(order.total)}</td>
        </tr>
      </table>
      <div style="background-color:#f4f4f5;border-radius:10px;padding:14px 18px;">
        <p style="margin:0 0 6px 0;color:#8a8a8e;font-size:12px;letter-spacing:0.5px;text-transform:uppercase;">Delivering to</p>
        <p style="margin:0 0 10px 0;color:{BRAND_DARK};font-size:14px;line-height:1.4;">{order.delivery_address}</p>
        <p style="margin:0;color:#8a8a8e;font-size:12px;letter-spacing:0.5px;text-transform:uppercase;">Payment method</p>
        <p style="margin:0;color:{BRAND_DARK};font-size:14px;">{order.payment_method}</p>
      </div>
    """

    try:
        _send_email(
            email,
            f"Machassan order {order.order_number} confirmed",
            plain_body,
            _email_shell(f"Your Machassan order {order.order_number} is confirmed", body_html),
        )
    except (smtplib.SMTPException, OSError) as exc:
        raise NotificationError(f"Failed to send order confirmation email: {exc}") from exc
