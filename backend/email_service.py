import os
import resend
from dotenv import load_dotenv

load_dotenv()

resend.api_key = os.getenv("RESEND_API_KEY", "")
FROM_ADDRESS = os.getenv("EMAIL_FROM", "Propella <noreply@propella.app>")
APP_URL = os.getenv("APP_URL", "http://localhost:3000")


def send_org_invite(to_email: str, org_name: str, raw_token: str, invitation_id: str):
    magic_link = f"{APP_URL}/onboarding?id={invitation_id}&token={raw_token}"
    resend.Emails.send({
        "from": FROM_ADDRESS,
        "to": to_email,
        "subject": f"You've been invited to join {org_name} on Propella",
        "html": f"""
        <div style="font-family:sans-serif;max-width:480px;margin:auto">
          <h2>Welcome to Propella</h2>
          <p>You have been set up as the admin for <strong>{org_name}</strong>.</p>
          <p>Click the button below to activate your account. This link expires in 7 days.</p>
          <a href="{magic_link}"
             style="display:inline-block;padding:12px 24px;background:#4F46E5;
                    color:#fff;border-radius:6px;text-decoration:none;font-weight:600">
            Activate Account
          </a>
          <p style="color:#666;font-size:12px;margin-top:24px">
            If you did not expect this email, please ignore it.
          </p>
        </div>
        """,
    })


def send_password_reset(to_email: str, raw_token: str):
    reset_link = f"{APP_URL}/reset-password?token={raw_token}"
    resend.Emails.send({
        "from": FROM_ADDRESS,
        "to": to_email,
        "subject": "Reset your Propella password",
        "html": f"""
        <div style="font-family:sans-serif;max-width:480px;margin:auto">
          <h2>Password Reset</h2>
          <p>Click the button below to reset your password. This link expires in 1 hour.</p>
          <a href="{reset_link}"
             style="display:inline-block;padding:12px 24px;background:#4F46E5;
                    color:#fff;border-radius:6px;text-decoration:none;font-weight:600">
            Reset Password
          </a>
          <p style="color:#666;font-size:12px;margin-top:24px">
            If you did not request this, please ignore it.
          </p>
        </div>
        """,
    })
