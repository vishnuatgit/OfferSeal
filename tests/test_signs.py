"""Each warning check: a clear hit, a near miss that must not fire, empty input, and Hinglish."""

import pytest

from hireproof import engine
from hireproof.report import Document, Status

CASES = {
    "fee_request": [
        ("hit", "Pay the registration fee of Rs. 1,500 to confirm your joining.", True),
        ("hit", "A refundable security deposit of INR 4,999 must be transferred before joining.", True),
        ("near miss", "No fee is charged at any stage of our hiring process.", False),
        ("near miss", "Relocation charges up to Rs. 30,000 will be reimbursed.", False),
        ("near miss", "You will receive a joining bonus of INR 50,000.", False),
        ("hinglish", "Joining ke liye registration fees 999 rupees jama karna hoga.", True),
        ("hinglish", "Training kit ke liye ₹2000 bhejna hai.", True),
    ],
    "payment_details": [
        ("hit", "Send the amount to UPI ID hrdesk@ybl today.", True),
        ("hit", "Account No: 123456789012, IFSC: SBIN0001234.", True),
        ("hit", "Pay here: https://rzp.io/l/abc123", True),
        ("near miss", "Please share your bank account number and IFSC for salary credit.", False),
        ("near miss", "Write to hr@company.example for questions.", False),
        ("hinglish", "QR code scan karke pay karein, ya paise is UPI par bhejein: jobs.desk@okaxis", True),
    ],
    "sensitive_request": [
        ("hit", "Please share the OTP you receive to complete verification.", True),
        ("hit", "Send your Aadhaar card and PAN card copy to register for the interview.", True),
        ("near miss", "We will never ask for your OTP or bank password.", False),
        ("near miss", "On your joining day, bring your Aadhaar card and PAN card for verification.", False),
        ("hinglish", "Jo OTP aaya hai wo WhatsApp par bhej do.", True),
    ],
    "free_mail_sender": [
        ("hit", "From: HR Team <careers.bigco@gmail.com>", True),
        ("hit", "Reply to hiring.desk@yahoo.com with your resume.", True),
        ("near miss", "Reply to careers@acme.example with your questions.", False),
        ("near miss", "Candidate email: student123@gmail.com", False),
        ("hinglish", "Apna resume hrteam.jobs@outlook.com par bhejo.", True),
    ],
    "pressure_language": [
        ("hit", "Confirm within 24 hours or the offer is cancelled.", True),
        ("hit", "Only 3 seats left. Limited seats available.", True),
        ("near miss", "Please accept this offer within 7 days.", False),
        ("near miss", "Please do not disclose the terms of this offer, including salary, to anyone.", False),
        ("hinglish", "Aaj hi payment karo, kisi ko mat batana.", True),
    ],
    "chat_only_process": [
        ("hit", "You are selected directly. No interview is required.", True),
        ("hit", "Join our Telegram group for onboarding: t.me/jobsdesk", True),
        ("near miss", "Following your interview last week, we are pleased to offer you the role.", False),
        ("near miss", "You can also call our office for directions.", False),
        ("hinglish", "Bina interview ke selection ho gaya hai, onboarding WhatsApp par hogi.", True),
    ],
    "risky_links": [
        ("hit", "Install the app: http://example.test/files/tasks.apk", True),
        ("hit", "Register here: https://forms.gle/AbCdEf", True),
        ("hit", "Details: https://bit.ly/3xYz", True),
        ("near miss", "See our careers page at https://careers.acme.example/jobs.", False),
        ("hinglish", "Ye app download karo: taskpay.apk aur paise kamao.", True),
    ],
}


@pytest.mark.parametrize(
    "check,kind,text,fires",
    [(c, k, t, f) for c, rows in CASES.items() for k, t, f in rows],
    ids=lambda v: v if isinstance(v, str) and len(v) < 25 else None,
)
def test_check(check, kind, text, fires):
    result = engine.run(Document(text=text)).by_id(check)
    assert (result.status == Status.WARNING) is fires, (check, text, result)
    if fires:
        assert result.evidence and all(ev.quote for ev in result.evidence)
        assert result.why


@pytest.mark.parametrize("check", list(CASES))
def test_empty_input(check):
    assert engine.run(Document(text="")).by_id(check).status == Status.NOT_APPLICABLE
    assert engine.run(Document(text="   \n ")).by_id(check).status == Status.NOT_APPLICABLE


def test_every_warning_quotes_text_from_the_input():
    text = "Pay Rs. 2,000 registration fee to hr@ybl within 2 hours. No interview. Share OTP. bit.ly/x"
    report = engine.run(Document(text=text))
    for c in report.checks:
        for ev in c.evidence:
            assert ev.quote in text and (ev.match is None or ev.match in ev.quote)


def test_invisible_characters_do_not_hide_keywords():
    text = "Pay the regis​tration f‍ee of Rs. 1,500 now."
    assert engine.run(Document(text=text)).by_id("fee_request").status == Status.WARNING
