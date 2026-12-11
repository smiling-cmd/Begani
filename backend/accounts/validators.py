UNIVERSITY_EMAIL_SUFFIX = ".ac.ke"
UNIVERSITY_EMAIL_ERROR = "Use your university email, ending in .ac.ke."


def is_university_email(email: str) -> bool:
    return email.strip().lower().endswith(UNIVERSITY_EMAIL_SUFFIX)
