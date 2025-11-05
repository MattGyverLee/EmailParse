"""
Fast Rule-Based Email Filtering
Handles obvious email decisions without LLM calls for 70%+ of cases
"""

import logging
import re
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
from dataclasses import dataclass

@dataclass
class FastRuleResult:
    """Result from fast rule evaluation"""
    decision: str  # KEEP, JUNK-CANDIDATE, or None (needs LLM)
    confidence: float
    reasoning: str
    category: str
    rule_name: str
    key_factors: List[str]

class FastRuleEngine:
    """Fast rule-based decision engine for obvious email cases"""

    def __init__(self):
        self.logger = logging.getLogger(__name__)

        # Compile regex patterns once for performance
        self.patterns = {
            'unsubscribe': re.compile(r'unsubscribe|opt-out|manage preferences', re.IGNORECASE),
            'verification': re.compile(r'verification code|verify your|confirm your email|one-time password|OTP', re.IGNORECASE),
            'receipt': re.compile(r'receipt|order confirmation|payment confirmation|transaction|invoice', re.IGNORECASE),
            'newsletter': re.compile(r'newsletter|digest|weekly update|monthly roundup', re.IGNORECASE),
            'notification': re.compile(r'notification|alert|reminder', re.IGNORECASE),
            'noreply': re.compile(r'noreply|no-reply|donotreply|do-not-reply', re.IGNORECASE),
            'automated': re.compile(r'automated|automatic|do not reply', re.IGNORECASE),
        }

        # Known transaction domains
        self.transaction_domains = {
            'paypal.com', 'amazon.com', 'ebay.com', 'stripe.com',
            'square.com', 'apple.com', 'google.com', 'venmo.com',
            'doordash.com', 'ubereats.com', 'uber.com', 'lyft.com',
        }

        # Important senders that should always be kept
        self.vip_senders = {
            'matthew_lee@wycliffe.org',
        }

    def evaluate(self, email_data: Dict[str, Any]) -> Optional[FastRuleResult]:
        """
        Evaluate email against fast rules

        Args:
            email_data: Email data dictionary with id, subject, from, date, body, etc.

        Returns:
            FastRuleResult if a rule matches, None if LLM analysis needed
        """
        try:
            # Extract basic info
            sender = email_data.get('from', '').lower()
            subject = email_data.get('subject', '')
            body = email_data.get('body', email_data.get('markdown', ''))
            labels = email_data.get('labels', [])
            is_starred = self._check_starred(email_data)
            age_days = self._calculate_age_days(email_data.get('date'))

            # Rule 1: Starred messages always kept
            if is_starred:
                return FastRuleResult(
                    decision='KEEP',
                    confidence=1.0,
                    reasoning='Email is starred - marked as important by user',
                    category='Important Personal/Professional',
                    rule_name='starred_message',
                    key_factors=['Starred by user', 'User-marked importance']
                )

            # Rule 2: VIP senders always kept
            for vip in self.vip_senders:
                if vip.lower() in sender:
                    return FastRuleResult(
                        decision='KEEP',
                        confidence=1.0,
                        reasoning=f'Email from VIP sender: {vip}',
                        category='Important Personal/Professional',
                        rule_name='vip_sender',
                        key_factors=['VIP sender', 'Always keep policy']
                    )

            # Rule 3: Verification codes/password resets > 24 hours old
            if age_days and age_days >= 1:
                if self.patterns['verification'].search(subject) or self.patterns['verification'].search(body[:500]):
                    return FastRuleResult(
                        decision='JUNK-CANDIDATE',
                        confidence=0.95,
                        reasoning='Verification code or password reset link older than 24 hours - expired',
                        category='Time-Sensitive Expired Content',
                        rule_name='expired_verification',
                        key_factors=[f'{age_days} days old', 'Verification/password reset', 'Expired security link']
                    )

            # Rule 4: Old newsletters (>30 days) from non-VIP senders
            if age_days and age_days > 30:
                # Check if it's a newsletter
                is_newsletter = (
                    self.patterns['newsletter'].search(subject) or
                    self.patterns['newsletter'].search(body[:500]) or
                    self.patterns['unsubscribe'].search(body)
                )

                # Make sure it's not from a VIP
                from_vip = any(vip.lower() in sender for vip in self.vip_senders)

                if is_newsletter and not from_vip:
                    return FastRuleResult(
                        decision='JUNK-CANDIDATE',
                        confidence=0.9,
                        reasoning=f'Newsletter older than 30 days ({age_days} days) - content is outdated',
                        category='Commercial/Marketing',
                        rule_name='old_newsletter',
                        key_factors=[f'{age_days} days old', 'Newsletter content', 'Outdated information']
                    )

            # Rule 5: Transaction receipts from known vendors after 3+ days
            if age_days and age_days >= 3:
                sender_domain = self._extract_domain(sender)
                is_transaction = (
                    sender_domain in self.transaction_domains or
                    self.patterns['receipt'].search(subject)
                )

                if is_transaction:
                    # Check if it's NOT a high-value purchase (look for amounts > $100)
                    is_high_value = self._check_high_value(subject, body)

                    if not is_high_value:
                        return FastRuleResult(
                            decision='JUNK-CANDIDATE',
                            confidence=0.85,
                            reasoning=f'Transaction receipt older than 3 days - can be retrieved from vendor account',
                            category='Transaction Receipts (After 3+ Days)',
                            rule_name='old_transaction',
                            key_factors=[f'{age_days} days old', 'Transaction cleared', 'Available in vendor account']
                        )

            # Rule 6: Very old emails (>180 days) with automated/noreply sender
            if age_days and age_days > 180:
                is_automated = (
                    self.patterns['noreply'].search(sender) or
                    self.patterns['automated'].search(body[:500])
                )

                if is_automated:
                    return FastRuleResult(
                        decision='JUNK-CANDIDATE',
                        confidence=0.8,
                        reasoning=f'Automated email over 6 months old ({age_days} days) - very unlikely to be relevant',
                        category='Automated System Messages (Low Value)',
                        rule_name='old_automated',
                        key_factors=[f'{age_days} days old', 'Automated sender', 'Very outdated']
                    )

            # Rule 7: Social media notifications older than 7 days
            if age_days and age_days > 7:
                social_patterns = [
                    'facebook', 'linkedin', 'twitter', 'instagram',
                    'you have a new connection', 'liked your post',
                    'commented on your', 'tagged you in'
                ]

                is_social = any(pattern in sender.lower() or pattern in subject.lower()
                              for pattern in social_patterns)

                if is_social:
                    return FastRuleResult(
                        decision='JUNK-CANDIDATE',
                        confidence=0.9,
                        reasoning='Social media notification older than 7 days - content no longer relevant',
                        category='Social Media & Platform Notifications',
                        rule_name='old_social_notification',
                        key_factors=[f'{age_days} days old', 'Social media notification', 'Outdated']
                    )

            # No fast rule matched - needs LLM analysis
            return None

        except Exception as e:
            self.logger.error(f"Error in fast rule evaluation: {e}")
            return None

    def _check_starred(self, email_data: Dict[str, Any]) -> bool:
        """Check if email is starred using multiple methods"""
        # Check explicit flag
        if email_data.get('is_starred'):
            return True

        # Check labels
        labels = email_data.get('labels', [])
        if isinstance(labels, list):
            starred_labels = ['STARRED', 'IMPORTANT', '\\Flagged']
            if any(label in labels for label in starred_labels):
                return True

        return False

    def _calculate_age_days(self, date_str: Any) -> Optional[int]:
        """Calculate email age in days"""
        try:
            if isinstance(date_str, datetime):
                email_date = date_str
            elif isinstance(date_str, str):
                # Try parsing common date formats
                try:
                    email_date = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
                except:
                    try:
                        email_date = datetime.strptime(date_str, '%Y-%m-%d %H:%M:%S')
                    except:
                        return None
            else:
                return None

            age = datetime.now() - email_date.replace(tzinfo=None)
            return age.days

        except Exception as e:
            self.logger.debug(f"Could not calculate age: {e}")
            return None

    def _extract_domain(self, email_address: str) -> str:
        """Extract domain from email address"""
        try:
            if '@' in email_address:
                return email_address.split('@')[-1].lower().strip('>')
            return ''
        except:
            return ''

    def _check_high_value(self, subject: str, body: str) -> bool:
        """Check if email mentions high-value purchase (>$100)"""
        # Look for dollar amounts
        amount_pattern = re.compile(r'\$\s*(\d+(?:,\d{3})*(?:\.\d{2})?)')

        # Search in subject and first 1000 chars of body
        text = subject + ' ' + body[:1000]
        matches = amount_pattern.findall(text)

        for match in matches:
            try:
                amount = float(match.replace(',', ''))
                if amount > 100:
                    return True
            except:
                continue

        return False

    def get_stats(self) -> Dict[str, Any]:
        """Get statistics about fast rule usage"""
        return {
            'total_rules': 7,
            'rule_categories': [
                'starred_message',
                'vip_sender',
                'expired_verification',
                'old_newsletter',
                'old_transaction',
                'old_automated',
                'old_social_notification'
            ],
            'expected_hit_rate': 0.70  # Expect 70% of emails to be decided by fast rules
        }
