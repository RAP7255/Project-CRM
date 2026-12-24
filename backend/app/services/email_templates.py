"""Clarity's default email templates and admin-editable template rendering.

The templates are intentionally stored as editable HTML with a small set of
named variables. Only customised templates live in the database; everything
else falls back to the versioned, branded defaults below so email delivery
always has a professional template even before an admin opens the editor.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.email_template import EmailTemplate
from app.models.user import User

BRAND_NAME = "Clarity"
BRAND_FROM_NAME = "Administrator - Clarity"
SUPPORT_FOOTER = (
    "support:- pilankarrajvardhan@gmail.com , 9146405670 "
    "copyright reserved Rajvardhan Pilankar"
)

TEMPLATE_KEYS: tuple[str, ...] = (
    "invite",
    "welcome",
    "password_reset",
    "notification",
    "mail_test",
)

VARIABLE_PATTERN = re.compile(r"{{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*}}")
MAX_SUBJECT_LENGTH = 255
MAX_HTML_LENGTH = 60_000

FORBIDDEN_HTML_TAGS = {
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "applet",
    "form",
    "input",
    "button",
    "select",
    "textarea",
    "meta",
    "link",
    "base",
    "svg",
    "math",
    "frame",
    "frameset",
    "template",
}
BLOCK_HTML_TAGS = {
    "address",
    "article",
    "aside",
    "blockquote",
    "div",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hr",
    "li",
    "main",
    "nav",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "tr",
    "ul",
}


class TemplateNotFoundError(LookupError):
    """Raised when an unknown template key is requested."""


class TemplateValidationError(ValueError):
    """Raised when an admin submits an unsafe or malformed template."""


@dataclass(frozen=True)
class TemplateVariable:
    name: str
    description: str
    sample: str


@dataclass(frozen=True)
class TemplateDefinition:
    key: str
    name: str
    description: str
    variables: tuple[TemplateVariable, ...]
    subject: str
    html_body: str


@dataclass(frozen=True)
class RenderedEmail:
    subject: str
    html_body: str
    text_body: str


# ---------------------------------------------------------------------------
# Branded HTML building blocks
# ---------------------------------------------------------------------------


def _layout(*, eyebrow: str, heading: str, content: str) -> str:
    """Wrap template content in the shared Clarity email shell.

    ``replace`` tokens are used instead of ``str.format`` so literal template
    variables such as ``{{invite_url}}`` remain intact.
    """

    page = """<!doctype html>
<html lang="en">
  <head>
    <title>Clarity CRM</title>
  </head>
  <body style="margin:0;padding:0;background-color:#eef4f1;color:#0f172a;font-family:'Segoe UI',-apple-system,BlinkMacSystemFont,'Helvetica Neue',Arial,sans-serif;-webkit-text-size-adjust:100%;-ms-text-size-adjust:100%;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="width:100%;border-collapse:collapse;background-color:#eef4f1;">
      <tr>
        <td align="center" style="padding:28px 14px;">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="width:100%;max-width:600px;border-collapse:separate;">
            <tr>
              <td style="padding:0 0 14px 0;font-family:'Segoe UI',-apple-system,BlinkMacSystemFont,'Helvetica Neue',Arial,sans-serif;font-size:12px;line-height:18px;color:#64748b;text-align:center;">
                Clarity &middot; Customer operations workspace
              </td>
            </tr>
            <tr>
              <td style="background-color:#ffffff;border:1px solid #d6e5df;border-radius:20px;overflow:hidden;box-shadow:0 14px 36px rgba(15,23,42,0.08);">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="width:100%;border-collapse:collapse;">
                  <tr>
                    <td style="padding:24px 32px;background-color:#047857;background-image:linear-gradient(135deg,#047857 0%,#065f46 100%);">
                      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="width:100%;border-collapse:collapse;">
                        <tr>
                          <td width="44" valign="middle" style="width:44px;">
                            <img src="{{logo_url}}" width="44" height="44" alt="Clarity" style="display:block;width:44px;height:44px;border:0;border-radius:12px;outline:none;text-decoration:none;">
                          </td>
                          <td valign="middle" style="padding-left:12px;font-family:'Segoe UI',-apple-system,BlinkMacSystemFont,'Helvetica Neue',Arial,sans-serif;">
                            <span style="display:block;font-size:22px;line-height:28px;font-weight:700;letter-spacing:-0.01em;color:#ffffff;">Clarity</span>
                            <span style="display:block;margin-top:2px;font-size:10px;line-height:15px;font-weight:700;letter-spacing:0.14em;text-transform:uppercase;color:#a7f3d0;">Customer operations</span>
                          </td>
                        </tr>
                      </table>
                    </td>
                  </tr>
                  <tr>
                    <td style="height:4px;line-height:4px;font-size:0;background-color:#34d399;background-image:linear-gradient(90deg,#34d399 0%,#6ee7b7 100%);">&nbsp;</td>
                  </tr>
                  <tr>
                    <td style="padding:36px 32px 30px 32px;font-family:'Segoe UI',-apple-system,BlinkMacSystemFont,'Helvetica Neue',Arial,sans-serif;">
                      <p style="margin:0 0 14px 0;font-size:11px;line-height:16px;font-weight:700;letter-spacing:0.14em;text-transform:uppercase;color:#047857;">[[EYEBROW]]</p>
                      <h1 style="margin:0 0 20px 0;font-size:26px;line-height:34px;font-weight:700;letter-spacing:-0.02em;color:#0f172a;">[[HEADING]]</h1>
                      [[CONTENT]]
                    </td>
                  </tr>
                </table>
              </td>
            </tr>
            <tr>
              <td style="padding:20px 8px 0 8px;text-align:center;font-family:'Segoe UI',-apple-system,BlinkMacSystemFont,'Helvetica Neue',Arial,sans-serif;">
                <p style="margin:0;font-size:11px;line-height:18px;color:#64748b;">Clarity &middot; Modern customer relationship management</p>
                <p style="margin:6px 0 0 0;font-size:11px;line-height:18px;color:#64748b;">[[SUPPORT]]</p>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""
    return (
        page.replace("[[EYEBROW]]", eyebrow)
        .replace("[[HEADING]]", heading)
        .replace("[[CONTENT]]", content)
        .replace("[[SUPPORT]]", SUPPORT_FOOTER)
    )


def _paragraph(text: str) -> str:
    return (
        '<p style="margin:0 0 16px 0;font-size:16px;line-height:26px;color:#334155;">'
        f"{text}</p>"
    )


def _button(label: str, href: str) -> str:
    return (
        '<table role="presentation" cellspacing="0" cellpadding="0" border="0" '
        'style="border-collapse:separate;margin:24px 0 22px 0;">'
        "<tr><td style=\"border-radius:12px;background-color:#059669;text-align:center;\">"
        f'<a href="{href}" style="display:inline-block;padding:14px 26px;font-family:\'Segoe UI\',-apple-system,BlinkMacSystemFont,\'Helvetica Neue\',Arial,sans-serif;font-size:15px;line-height:20px;font-weight:700;color:#ffffff;text-decoration:none;border-radius:12px;border:1px solid #059669;">{label}</a>'
        "</td></tr></table>"
    )


def _link_box(url: str, intro: str) -> str:
    return (
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" '
        'style="width:100%;border-collapse:separate;margin:0 0 18px 0;background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;">'
        '<tr><td style="padding:14px 16px;font-family:\'Segoe UI\',-apple-system,BlinkMacSystemFont,\'Helvetica Neue\',Arial,sans-serif;">'
        '<p style="margin:0 0 6px 0;font-size:12px;line-height:18px;color:#64748b;">'
        f"{intro}</p>"
        f'<p style="margin:0;font-size:12px;line-height:18px;color:#047857;word-break:break-all;"><a href="{url}" style="color:#047857;text-decoration:underline;word-break:break-all;">{url}</a></p>'
        "</td></tr></table>"
    )


def _callout(text: str) -> str:
    return (
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" '
        'style="width:100%;border-collapse:separate;margin:0 0 18px 0;background-color:#f0fdf8;border-left:3px solid #10b981;border-radius:8px;">'
        '<tr><td style="padding:12px 14px;font-family:\'Segoe UI\',-apple-system,BlinkMacSystemFont,\'Helvetica Neue\',Arial,sans-serif;font-size:13px;line-height:20px;color:#065f46;">'
        f"{text}</td></tr></table>"
    )


def _note(text: str) -> str:
    return (
        '<p style="margin:22px 0 0 0;padding-top:18px;border-top:1px solid #e2e8f0;'
        'font-size:12px;line-height:19px;color:#64748b;">'
        f"{text}</p>"
    )


# ---------------------------------------------------------------------------
# Variable metadata
# ---------------------------------------------------------------------------


def _common_variables() -> tuple[TemplateVariable, ...]:
    return (
        TemplateVariable(
            "company_name",
            "Brand name used across the email.",
            BRAND_NAME,
        ),
        TemplateVariable(
            "logo_url",
            "Public HTTPS URL for the Clarity logo image.",
            "",
        ),
    )


def _definition(
    *,
    key: str,
    name: str,
    description: str,
    subject: str,
    eyebrow: str,
    heading: str,
    content: str,
    variables: tuple[TemplateVariable, ...],
) -> TemplateDefinition:
    return TemplateDefinition(
        key=key,
        name=name,
        description=description,
        variables=(*variables, *_common_variables()),
        subject=subject,
        html_body=_layout(eyebrow=eyebrow, heading=heading, content=content),
    )


_DEFINITIONS: dict[str, TemplateDefinition] = {
    "invite": _definition(
        key="invite",
        name="Invitation",
        description="Sent when an admin invites a new teammate to the Clarity workspace.",
        subject="{{inviter_name}} invited you to join Clarity",
        eyebrow="Workspace invitation",
        heading="You're invited to Clarity",
        content=(
            _paragraph("Hello {{invitee_name}},")
            + _paragraph(
                "<strong>{{inviter_name}}</strong> has invited you to join the Clarity "
                "workspace as <strong style=\"color:#0f172a;\">{{role}}</strong>. "
                "Activate your account to choose your password and get started."
            )
            + _button("Activate my account", "{{invite_url}}")
            + _link_box(
                "{{invite_url}}",
                "Button not working? Copy and paste this secure link into your browser:",
            )
            + _callout(
                "This single-use invitation expires on <strong>{{expires_at}}</strong>."
            )
            + _note(
                "If you were not expecting this invitation, you can safely ignore this "
                "email. No account will be created without your action."
            )
        ),
        variables=(
            TemplateVariable("invitee_name", "Full name of the invited teammate.", "Aarav Mehta"),
            TemplateVariable(
                "inviter_name",
                "Full name of the admin who sent the invitation.",
                "Rajvardhan Pilankar",
            ),
            TemplateVariable("role", "Role label assigned to the invitee.", "Sales Agent"),
            TemplateVariable(
                "invite_url",
                "Single-use activation link for the invitation.",
                "https://claritycrmai.vercel.app/accept-invite?token=sample-invite-token",
            ),
            TemplateVariable(
                "expires_at",
                "Expiry date and time for the invitation link.",
                "27 Dec 2026, 18:00 UTC",
            ),
        ),
    ),
    "welcome": _definition(
        key="welcome",
        name="Welcome",
        description="Sent after an admin creates a new user account directly.",
        subject="Welcome to Clarity, {{user_name}}",
        eyebrow="Account ready",
        heading="Welcome to Clarity, {{user_name}}",
        content=(
            _paragraph("Hello {{user_name}},")
            + _paragraph(
                "<strong>{{actor_name}}</strong> has created your Clarity account as "
                "<strong style=\"color:#0f172a;\">{{role}}</strong>. Your workspace is "
                "ready when you are."
            )
            + '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" '
            'style="width:100%;border-collapse:separate;margin:0 0 20px 0;background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;">'
            '<tr><td style="padding:14px 16px;font-family:\'Segoe UI\',-apple-system,BlinkMacSystemFont,\'Helvetica Neue\',Arial,sans-serif;font-size:13px;line-height:21px;color:#475569;">'
            '<span style="display:block;margin:0 0 4px 0;"><strong style="color:#0f172a;">Work email:</strong> {{email}}</span>'
            '<span style="display:block;"><strong style="color:#0f172a;">Role:</strong> {{role}}</span>'
            "</td></tr></table>"
            + _paragraph(
                "Sign in with your work email and the temporary password provided to you "
                "by your administrator."
            )
            + _button("Sign in to Clarity", "{{sign_in_url}}")
            + _link_box(
                "{{sign_in_url}}",
                "Button not working? Open Clarity directly:",
            )
            + _note(
                "For your security, update your temporary password from "
                "Settings &rarr; Security after your first sign-in."
            )
        ),
        variables=(
            TemplateVariable("user_name", "Full name of the new user.", "Aarav Mehta"),
            TemplateVariable(
                "actor_name",
                "Full name of the admin who created the account.",
                "Rajvardhan Pilankar",
            ),
            TemplateVariable("email", "Work email address for sign-in.", "aarav.mehta@clarity.com"),
            TemplateVariable("role", "Role label for the new account.", "Sales Agent"),
            TemplateVariable(
                "sign_in_url",
                "Workspace sign-in link.",
                "https://claritycrmai.vercel.app/login",
            ),
        ),
    ),
    "password_reset": _definition(
        key="password_reset",
        name="Password reset",
        description="Sent when a user requests a self-service password reset link.",
        subject="Reset your Clarity password",
        eyebrow="Password reset",
        heading="Let's get you back in",
        content=(
            _paragraph("Hello {{user_name}},")
            + _paragraph(
                "We received a request to reset the password for your Clarity account. "
                "Choose a new password below. For your security, the link is valid for a "
                "limited time and can be used only once."
            )
            + _button("Choose a new password", "{{reset_url}}")
            + _link_box(
                "{{reset_url}}",
                "Button not working? Copy and paste this secure link into your browser:",
            )
            + _callout(
                "This link expires on <strong>{{expires_at}}</strong>."
            )
            + _note(
                "If you did not request a password reset, you can ignore this email. "
                "Your current password will stay the same."
            )
        ),
        variables=(
            TemplateVariable("user_name", "Full name of the account holder.", "Aarav Mehta"),
            TemplateVariable(
                "reset_url",
                "Single-use password reset link.",
                "https://claritycrmai.vercel.app/reset-password?token=sample-reset-token",
            ),
            TemplateVariable(
                "expires_at",
                "Expiry date and time for the reset link.",
                "24 Dec 2026, 18:00 UTC",
            ),
        ),
    ),
    "notification": _definition(
        key="notification",
        name="Notification alerts",
        description="Sent for enabled workspace alerts such as lead assignments and updates.",
        subject="{{title}}",
        eyebrow="Activity alert",
        heading="{{title}}",
        content=(
            _paragraph("Hello {{user_name}},")
            + _paragraph("{{body}}")
            + _button("Open Clarity", "{{action_url}}")
            + _link_box(
                "{{action_url}}",
                "Open the workspace directly:",
            )
            + _note(
                "You are receiving this email because email alerts are enabled on your "
                "account. Manage your preferences in Settings &rarr; Notifications."
            )
        ),
        variables=(
            TemplateVariable("user_name", "Full name of the recipient.", "Aarav Mehta"),
            TemplateVariable("title", "Alert title.", "New lead assigned to you"),
            TemplateVariable(
                "body",
                "Alert summary text.",
                "A new enterprise lead has been assigned to your pipeline and is ready for review.",
            ),
            TemplateVariable(
                "action_url",
                "Absolute link to open the relevant record or workspace page.",
                "https://claritycrmai.vercel.app/leads",
            ),
        ),
    ),
    "mail_test": _definition(
        key="mail_test",
        name="Mail account test",
        description="Sent to verify that a personal mail account can deliver workspace email.",
        subject="Clarity mail account test",
        eyebrow="Mail account check",
        heading="Your mail account is ready",
        content=(
            _paragraph("Hello {{user_name}},")
            + _paragraph(
                "This is a test message from Clarity. If you received it, your mail "
                "account <strong style=\"color:#0f172a;\">{{email}}</strong> is working "
                "correctly and ready to send invitations, password resets, and workspace "
                "notifications."
            )
            + _button("Open Clarity", "{{sign_in_url}}")
            + '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" '
            'style="width:100%;border-collapse:separate;margin:4px 0 0 0;background-color:#ecfdf5;border:1px solid #a7f3d0;border-radius:12px;">'
            '<tr><td style="padding:14px 16px;font-family:\'Segoe UI\',-apple-system,BlinkMacSystemFont,\'Helvetica Neue\',Arial,sans-serif;font-size:14px;line-height:22px;font-weight:700;color:#065f46;">&#10003; Delivery verified</td></tr></table>'
            + _note("No further action is needed. You can close this message.")
        ),
        variables=(
            TemplateVariable("user_name", "Full name of the account holder.", "Aarav Mehta"),
            TemplateVariable(
                "email",
                "Mailbox address being tested.",
                "aarav.mehta@clarity.com",
            ),
            TemplateVariable(
                "sign_in_url",
                "Workspace sign-in link.",
                "https://claritycrmai.vercel.app/login",
            ),
        ),
    ),
}


def get_definition(key: str) -> TemplateDefinition:
    try:
        return _DEFINITIONS[key]
    except KeyError:
        raise TemplateNotFoundError(f"Unknown email template: {key}") from None


def template_keys() -> tuple[str, ...]:
    return TEMPLATE_KEYS


def _logo_url() -> str:
    return get_settings().workspace_logo_url


def variable_payload(definition: TemplateDefinition) -> list[dict[str, str]]:
    logo_url = _logo_url()
    items: list[dict[str, str]] = []
    for variable in definition.variables:
        sample = logo_url if variable.name == "logo_url" else variable.sample
        items.append(
            {
                "name": variable.name,
                "description": variable.description,
                "sample": sample,
            }
        )
    return items


def sample_variables(key: str) -> dict[str, str]:
    get_definition(key)
    frontend = get_settings().frontend_url.rstrip("/")
    samples: dict[str, str] = {
        "company_name": BRAND_NAME,
        "logo_url": _logo_url(),
        "invitee_name": "Aarav Mehta",
        "inviter_name": "Rajvardhan Pilankar",
        "role": "Sales Agent",
        "invite_url": f"{frontend}/accept-invite?token=sample-invite-token",
        "expires_at": "27 Dec 2026, 18:00 UTC",
        "user_name": "Aarav Mehta",
        "actor_name": "Rajvardhan Pilankar",
        "email": "aarav.mehta@clarity.com",
        "sign_in_url": f"{frontend}/login",
        "reset_url": f"{frontend}/reset-password?token=sample-reset-token",
        "title": "New lead assigned to you",
        "body": "A new enterprise lead has been assigned to your pipeline and is ready for review.",
        "action_url": f"{frontend}/leads",
    }
    return samples


# ---------------------------------------------------------------------------
# Validation, rendering and text generation
# ---------------------------------------------------------------------------


class _SafetyParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.problems: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._inspect(tag, attrs)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._inspect(tag, attrs)

    def _inspect(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = tag.lower()
        if name in FORBIDDEN_HTML_TAGS:
            self.problems.append(f"<{name}> is not allowed in email templates")
        for attr_name, attr_value in attrs:
            attr = (attr_name or "").lower()
            value = html.unescape(attr_value or "")
            compact = re.sub(r"[\s\x00-\x1f]+", "", value).lower()
            if attr.startswith("on"):
                self.problems.append(f"Event handler attribute '{attr}' is not allowed")
            if attr == "srcdoc":
                self.problems.append("The srcdoc attribute is not allowed")
            if attr in {"href", "src", "action", "formaction", "poster", "background"}:
                if compact.startswith(("javascript:", "vbscript:", "data:")):
                    self.problems.append(
                        f"The '{attr}' attribute cannot use a javascript, vbscript, or data URL"
                    )
            if attr == "style" and ("expression(" in compact or "javascript:" in compact):
                self.problems.append("Unsafe CSS expressions are not allowed in styles")


def _validate_placeholders(text: str, allowed: set[str], field_name: str) -> None:
    names = VARIABLE_PATTERN.findall(text)
    unknown = sorted({name for name in names if name not in allowed})
    if unknown:
        raise TemplateValidationError(
            f"Unknown variable in {field_name}: {', '.join('{{' + name + '}}' for name in unknown)}. "
            f"Available variables: {', '.join('{{' + name + '}}' for name in sorted(allowed))}."
        )
    without_variables = VARIABLE_PATTERN.sub("", text)
    if "{{" in without_variables or "}}" in without_variables:
        raise TemplateValidationError(
            f"Malformed placeholder in {field_name}. Use double braces, for example {{{{user_name}}}}."
        )


def validate_template_content(key: str, subject: str, html_body: str) -> tuple[str, str]:
    """Validate and clean an admin-edited template, returning safe values."""

    definition = get_definition(key)
    allowed = {variable.name for variable in definition.variables}

    if not isinstance(subject, str):
        raise TemplateValidationError("Subject must be text")
    cleaned_subject = " ".join(subject.replace("\x00", "").split())
    if not cleaned_subject:
        raise TemplateValidationError("Subject cannot be empty")
    if len(cleaned_subject) > MAX_SUBJECT_LENGTH:
        raise TemplateValidationError(
            f"Subject cannot be longer than {MAX_SUBJECT_LENGTH} characters"
        )
    _validate_placeholders(cleaned_subject, allowed, "subject")

    if not isinstance(html_body, str):
        raise TemplateValidationError("HTML body must be text")
    cleaned_html = html_body.replace("\x00", "").strip()
    if not cleaned_html:
        raise TemplateValidationError("HTML body cannot be empty")
    if len(cleaned_html) > MAX_HTML_LENGTH:
        raise TemplateValidationError(
            f"HTML body cannot be longer than {MAX_HTML_LENGTH} characters"
        )
    _validate_placeholders(cleaned_html, allowed, "HTML body")

    parser = _SafetyParser()
    parser.feed(cleaned_html)
    parser.close()
    if parser.problems:
        raise TemplateValidationError(parser.problems[0])

    return cleaned_subject, cleaned_html


def _substitute(
    template: str,
    variables: dict[str, Any],
    *,
    html_context: bool,
) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        value = variables.get(name, "")
        text = "" if value is None else str(value)
        if not html_context:
            return " ".join(text.split())
        escaped = html.escape(text, quote=True)
        return (
            escaped.replace("\r\n", "\n")
            .replace("\r", "\n")
            .replace("\n", "<br>")
        )

    return VARIABLE_PATTERN.sub(replace, template)


class _TextExtractor(HTMLParser):
    """Turn rendered email HTML into a readable plain-text alternative."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0
        self._links: list[dict[str, Any]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = tag.lower()
        if name in {"head", "style", "script", "title"}:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if name == "br":
            self.parts.append("\n")
        elif name in BLOCK_HTML_TAGS:
            self.parts.append("\n")
        elif name in {"td", "th"}:
            self.parts.append(" ")
        elif name == "a":
            self._links.append({"href": dict(attrs).get("href") or "", "parts": []})

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "br":
            if not self._skip_depth:
                self.parts.append("\n")
        else:
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        name = tag.lower()
        if name in {"head", "style", "script", "title"}:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth:
            return
        if name == "a" and self._links:
            link = self._links.pop()
            label = " ".join("".join(link["parts"]).split())
            href = str(link["href"]).strip()
            if href and label and href not in label:
                rendered = f"{label}: {href}"
            else:
                rendered = label or href
            if self._links:
                self._links[-1]["parts"].append(rendered)
            else:
                self.parts.append(rendered)
        elif name in BLOCK_HTML_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._links:
            self._links[-1]["parts"].append(data)
        else:
            self.parts.append(data)


def html_to_text(html_body: str) -> str:
    parser = _TextExtractor()
    parser.feed(html_body)
    parser.close()
    raw = "".join(parser.parts).replace("\xa0", " ")
    lines = [" ".join(line.split()) for line in raw.splitlines()]
    cleaned: list[str] = []
    for line in lines:
        if line:
            cleaned.append(line)
        elif cleaned and cleaned[-1] != "":
            cleaned.append("")
    while cleaned and cleaned[-1] == "":
        cleaned.pop()
    return "\n".join(cleaned)


def _render(
    subject_template: str,
    html_template: str,
    variables: dict[str, Any],
    *,
    fallback_subject: str,
) -> RenderedEmail:
    merged = {"company_name": BRAND_NAME, "logo_url": _logo_url(), **variables}
    subject = _substitute(subject_template, merged, html_context=False)
    subject = " ".join(subject.split())[:MAX_SUBJECT_LENGTH] or fallback_subject
    html_body = _substitute(html_template, merged, html_context=True)
    text_body = html_to_text(html_body)
    return RenderedEmail(subject=subject, html_body=html_body, text_body=text_body)


# ---------------------------------------------------------------------------
# Persistence helpers
# ---------------------------------------------------------------------------


def _row_map(db: Session) -> dict[str, EmailTemplate]:
    rows = db.query(EmailTemplate).all()
    return {row.key: row for row in rows}


def _updated_by_names(db: Session, rows: list[EmailTemplate]) -> dict[int, str]:
    ids = {row.updated_by_id for row in rows if row.updated_by_id is not None}
    if not ids:
        return {}
    users = db.query(User.id, User.full_name).filter(User.id.in_(ids)).all()
    return {user_id: full_name for user_id, full_name in users}


def _view(
    db: Session,
    definition: TemplateDefinition,
    row: EmailTemplate | None,
    names: dict[int, str] | None = None,
) -> dict[str, Any]:
    updated_by_name = None
    if row is not None and row.updated_by_id is not None:
        if names is None:
            updated_by_name = (
                db.query(User.full_name).filter(User.id == row.updated_by_id).scalar()
            )
        else:
            updated_by_name = names.get(row.updated_by_id)
    return {
        "key": definition.key,
        "name": definition.name,
        "description": definition.description,
        "subject": row.subject if row is not None else definition.subject,
        "html_body": row.html_body if row is not None else definition.html_body,
        "is_customized": row is not None,
        "variables": variable_payload(definition),
        "updated_at": row.updated_at if row is not None else None,
        "updated_by_name": updated_by_name,
    }


def list_template_views(db: Session) -> list[dict[str, Any]]:
    rows = _row_map(db)
    ordered_rows = [rows[definition.key] for definition in _DEFINITIONS.values() if definition.key in rows]
    names = _updated_by_names(db, ordered_rows)
    return [
        _view(db, _DEFINITIONS[key], rows.get(key), names)
        for key in TEMPLATE_KEYS
    ]


def get_template_view(db: Session, key: str) -> dict[str, Any]:
    definition = get_definition(key)
    row = db.query(EmailTemplate).filter(EmailTemplate.key == key).first()
    return _view(db, definition, row)


def save_template(
    db: Session,
    key: str,
    subject: str,
    html_body: str,
    actor: User,
) -> dict[str, Any]:
    definition = get_definition(key)
    cleaned_subject, cleaned_html = validate_template_content(key, subject, html_body)
    row = db.query(EmailTemplate).filter(EmailTemplate.key == key).first()
    if row is None:
        row = EmailTemplate(
            key=key,
            subject=cleaned_subject,
            html_body=cleaned_html,
            updated_by_id=actor.id,
        )
        db.add(row)
    else:
        row.subject = cleaned_subject
        row.html_body = cleaned_html
        row.updated_by_id = actor.id
        row.updated_at = datetime.utcnow()
    db.flush()
    db.refresh(row)
    return _view(db, definition, row)


def reset_template(db: Session, key: str) -> tuple[dict[str, Any], bool]:
    definition = get_definition(key)
    row = db.query(EmailTemplate).filter(EmailTemplate.key == key).first()
    existed = row is not None
    if row is not None:
        db.delete(row)
        db.flush()
    return _view(db, definition, None), existed


def _active_content(
    db: Session,
    key: str,
    subject_override: str | None,
    html_body_override: str | None,
) -> tuple[str, str]:
    definition = get_definition(key)
    row = db.query(EmailTemplate).filter(EmailTemplate.key == key).first()
    subject_template = (
        subject_override
        if subject_override is not None
        else (row.subject if row is not None else definition.subject)
    )
    html_template = (
        html_body_override
        if html_body_override is not None
        else (row.html_body if row is not None else definition.html_body)
    )
    return validate_template_content(key, subject_template, html_template)


def render_email_template(
    db: Session,
    key: str,
    variables: dict[str, Any],
) -> RenderedEmail:
    """Render the saved (or default) template for an outgoing email."""

    definition = get_definition(key)
    subject_template, html_template = _active_content(db, key, None, None)
    return _render(
        subject_template,
        html_template,
        {"company_name": BRAND_NAME, **variables},
        fallback_subject=definition.name,
    )


def preview_template(
    db: Session,
    key: str,
    subject_override: str | None = None,
    html_body_override: str | None = None,
) -> RenderedEmail:
    """Render a draft or saved template with realistic sample values."""

    definition = get_definition(key)
    subject_template, html_template = _active_content(
        db, key, subject_override, html_body_override
    )
    return _render(
        subject_template,
        html_template,
        sample_variables(key),
        fallback_subject=definition.name,
    )
