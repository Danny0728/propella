import re

def normalize_phone(phone: str, default_country: str = None) -> str:
    if not phone:
        return phone
    
    phone = str(phone).strip()
    
    # Remove Excel float artifact
    if phone.endswith('.0'):
        phone = phone[:-2]
    
    # Remove formatting chars except + and digits
    phone = re.sub(r'[\s\-\(\)\/\.]', '', phone)
    
    # Already has + prefix — clean and return
    if phone.startswith('+'):
        return re.sub(r'[^\d\+]', '', phone)
    
    # International prefix 00 → +
    if phone.startswith('00'):
        return '+' + re.sub(r'[^\d]', '', phone[2:])
    
    # Remove non-digits
    phone = re.sub(r'[^\d]', '', phone)
    if len(phone) < 5:
        return phone

    # Apply default country if given
    if default_country:
        codes = {
            'IN': ('+91', ['6','7','8','9'], 10),
            'AE': ('+971', ['5','4','2'], 9),
            'GB': ('+44', ['7','1','2'], 10),
            'US': ('+1',  [], 10),
            'SA': ('+966',['5'], 9),
            'PK': ('+92', ['3'], 10),
            'QA': ('+974',['3','5','6','7'], 8),
            'SG': ('+65', [], 8),
            'AU': ('+61', ['4'], 9),
        }
        if default_country in codes:
            code, prefixes, length = codes[default_country]
            code_digits = code.replace('+', '')
            # Already has country code digits
            if phone.startswith(code_digits) and len(phone) == len(code_digits) + length:
                return '+' + phone
            # Just local number
            if len(phone) == length:
                return code + phone
            return code + phone

    # Auto-detect by known country code prefixes (order matters — longer first)
    country_prefixes = [
        ('966', 9),   # Saudi Arabia
        ('971', 9),   # UAE
        ('972', 8),   # Israel
        ('974', 8),   # Qatar
        ('965', 8),   # Kuwait
        ('973', 8),   # Bahrain
        ('968', 8),   # Oman
        ('963', 9),   # Syria
        ('961', 8),   # Lebanon
        ('962', 9),   # Jordan
        ('92',  10),  # Pakistan
        ('91',  10),  # India
        ('44',  10),  # UK
        ('86',  11),  # China
        ('81',  10),  # Japan
        ('82',  10),  # South Korea
        ('61',  9),   # Australia
        ('65',  8),   # Singapore
        ('27',  9),   # South Africa
        ('20',  10),  # Egypt
        ('234', 10),  # Nigeria
        ('254', 9),   # Kenya
        ('263', 9),   # Zimbabwe
        ('249', 9),   # Sudan
        ('1',   10),  # USA/Canada
        ('7',   10),  # Russia
    ]

    for prefix, local_len in country_prefixes:
        if phone.startswith(prefix) and len(phone) == len(prefix) + local_len:
            return '+' + phone

    # Indian mobile: 10 digits starting with 6-9
    if len(phone) == 10 and phone[0] in '6789':
        return '+91' + phone

    # UAE mobile: 9 digits starting with 5
    if len(phone) == 9 and phone[0] == '5':
        return '+971' + phone

    # UAE with leading 0: 0XXXXXXXXX
    if len(phone) == 10 and phone.startswith('0') and phone[1] in '5':
        return '+971' + phone[1:]

    # Indian with leading 0
    if len(phone) == 11 and phone.startswith('0') and phone[1] in '6789':
        return '+91' + phone[1:]

    return phone if phone else ''
