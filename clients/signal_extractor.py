"""
Email Signal Extraction
Extracts high-signal features from emails before LLM analysis
"""

import logging
import re
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta
from collections import Counter

class EmailSignalExtractor:
    """Fast rule-based signal extraction before LLM analysis"""

    def __init__(self):
        self.logger = logging.getLogger(__name__)

        # Compile regex patterns for performance
        self.patterns = {
            'unsubscribe': re.compile(r'unsubscribe|opt-out|manage preferences|update preferences', re.IGNORECASE),
            'verification': re.compile(r'verification code|verify your|confirm your email|one-time password|OTP|reset password', re.IGNORECASE),
            'receipt': re.compile(r'receipt|order confirmation|payment confirmation|transaction|invoice|purchase', re.IGNORECASE),
            'newsletter': re.compile(r'newsletter|digest|weekly update|monthly roundup|daily brief', re.IGNORECASE),
            'notification': re.compile(r'notification|alert|reminder', re.IGNORECASE),
            'noreply': re.compile(r'noreply|no-reply|donotreply|do-not-reply|automated|automatic', re.IGNORECASE),
            'action_words': re.compile(
                r'\b(please|action required|urgent|deadline|respond|reply|confirm|verify|'
                r'complete|submit|register|rsvp|attend|review|approve|accept|update|renew)\b',
                re.IGNORECASE
            ),
            'future_date': re.compile(r'(202[5-9]|20[3-9][0-9])-\d{2}-\d{2}'),  # Dates in future years
            'amount': re.compile(r'\$\s*(\d+(?:,\d{3})*(?:\.\d{2})?)'),
        }

        # Known domain categories
        self.domain_categories = {
            'TRANSACTION': {
                'paypal.com', 'amazon.com', 'ebay.com', 'stripe.com', 'square.com',
                'apple.com', 'google.com', 'venmo.com', 'doordash.com', 'ubereats.com',
                'uber.com', 'lyft.com', 'instacart.com', 'grubhub.com'
            },
            'SOCIAL': {
                'facebook.com', 'linkedin.com', 'twitter.com', 'instagram.com',
                'reddit.com', 'youtube.com', 'pinterest.com', 'tiktok.com',
                'facebookmail.com', 'linkedinmail.com'
            },
            'TECH': {
                'github.com', 'gitlab.com', 'stackoverflow.com', 'medium.com',
                'substack.com', 'notion.so', 'slack.com', 'discord.com'
            }
        }

        # VIP senders (always important)
        self.vip_patterns = [
            'matthew_lee@wycliffe.org',
        ]

    def extract_signals(self, email_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Extract key decision signals from email

        Args:
            email_data: Email data dictionary

        Returns:
            Dictionary of extracted signals
        """
        try:
            sender = email_data.get('from', '').lower()
            subject = email_data.get('subject', '')
            body = email_data.get('body', email_data.get('markdown', ''))
            labels = email_data.get('labels', [])
            date = email_data.get('date')

            # Extract basic signals
            signals = {
                # Metadata signals
                'sender': sender,
                'sender_domain': self._extract_domain(sender),
                'sender_type': self._classify_sender_type(sender, body),
                'subject': subject,
                'age_days': self._calculate_age_days(date),
                'is_starred': self._check_starred(email_data),
                'labels': labels,

                # Content signals
                'has_unsubscribe_link': bool(self.patterns['unsubscribe'].search(body)),
                'is_automated': self._detect_automation(sender, body),
                'has_future_dates': self._has_future_dates(body),
                'has_action_words': bool(self.patterns['action_words'].search(subject + ' ' + body[:500])),
                'action_word_count': len(self.patterns['action_words'].findall(body)),
                'is_verification': bool(self.patterns['verification'].search(subject + ' ' + body[:500])),
                'is_receipt': bool(self.patterns['receipt'].search(subject)),
                'is_newsletter': self._is_newsletter(sender, subject, body),

                # Extracted features
                'first_paragraph': self._extract_first_paragraph(body, max_chars=250),
                'key_phrases': self._extract_key_phrases(body, max_phrases=3),
                'highest_amount': self._extract_highest_amount(subject + ' ' + body),
                'question_count': body.count('?'),

                # Categorization hints
                'estimated_category': self._quick_categorize(sender, subject, body, date),
                'confidence_score': 0.0,  # To be set by categorization

                # Thread context
                'is_part_of_thread': email_data.get('thread_id') is not None,
                'thread_message_count': email_data.get('thread_message_count', 1),

                # VIP status
                'is_vip_sender': self._is_vip_sender(sender),
            }

            return signals

        except Exception as e:
            self.logger.error(f"Error extracting signals: {e}")
            return self._get_default_signals()

    def _extract_domain(self, email_address: str) -> str:
        """Extract domain from email address"""
        try:
            if '@' in email_address:
                domain = email_address.split('@')[-1].lower()
                # Remove any trailing characters like >
                domain = domain.strip('>).;')
                return domain
            return ''
        except:
            return ''

    def _classify_sender_type(self, sender: str, body: str) -> str:
        """Fast sender classification"""
        domain = self._extract_domain(sender)

        # Check VIP first
        if self._is_vip_sender(sender):
            return 'VIP'

        # Check against known categories
        for category, domains in self.domain_categories.items():
            if domain in domains:
                return category

        # Pattern-based classification
        if self.patterns['noreply'].search(sender):
            return 'AUTOMATED'

        if any(pattern in sender.lower() for pattern in ['newsletter', 'digest', 'marketing', 'promo']):
            return 'MARKETING'

        if any(pattern in domain for pattern in ['notification', 'alerts', 'news']):
            return 'NOTIFICATION'

        # Default to personal if no patterns match
        return 'PERSONAL'

    def _calculate_age_days(self, date_value: Any) -> Optional[int]:
        """Calculate email age in days"""
        try:
            if isinstance(date_value, datetime):
                email_date = date_value
            elif isinstance(date_value, str):
                # Try parsing common date formats
                try:
                    email_date = datetime.fromisoformat(date_value.replace('Z', '+00:00'))
                except:
                    try:
                        email_date = datetime.strptime(date_value, '%Y-%m-%d %H:%M:%S')
                    except:
                        return None
            else:
                return None

            age = datetime.now() - email_date.replace(tzinfo=None)
            return age.days

        except Exception as e:
            self.logger.debug(f"Could not calculate age: {e}")
            return None

    def _check_starred(self, email_data: Dict[str, Any]) -> bool:
        """Check if email is starred"""
        if email_data.get('is_starred'):
            return True

        labels = email_data.get('labels', [])
        if isinstance(labels, list):
            starred_labels = ['STARRED', 'IMPORTANT', '\\Flagged']
            if any(label in labels for label in starred_labels):
                return True

        return False

    def _detect_automation(self, sender: str, body: str) -> bool:
        """Detect if email is automated"""
        if self.patterns['noreply'].search(sender):
            return True

        # Check for automation phrases in body
        automation_phrases = [
            'this is an automated',
            'do not reply to this',
            'automatically generated',
            'unattended mailbox',
            'auto-generated'
        ]

        body_lower = body[:500].lower()
        return any(phrase in body_lower for phrase in automation_phrases)

    def _has_future_dates(self, body: str) -> bool:
        """Check if body contains future dates"""
        matches = self.patterns['future_date'].findall(body)
        if matches:
            current_year = datetime.now().year
            for match in matches:
                year = int(match.split('-')[0])
                if year >= current_year:
                    return True
        return False

    def _is_newsletter(self, sender: str, subject: str, body: str) -> bool:
        """Detect if email is a newsletter"""
        # Check sender
        if 'newsletter' in sender.lower() or 'digest' in sender.lower():
            return True

        # Check subject
        if self.patterns['newsletter'].search(subject):
            return True

        # Check for unsubscribe link (common in newsletters)
        if self.patterns['unsubscribe'].search(body):
            # Also check for newsletter-like content structure
            if any(word in subject.lower() for word in ['weekly', 'monthly', 'daily', 'update', 'roundup']):
                return True

        return False

    def _extract_first_paragraph(self, body: str, max_chars: int = 250) -> str:
        """Extract first paragraph from body"""
        paragraphs = body.split('\n\n')
        if paragraphs:
            first = paragraphs[0].strip()
            if len(first) > max_chars:
                return first[:max_chars] + '...'
            return first
        return ''

    def _extract_key_phrases(self, body: str, max_phrases: int = 3) -> List[str]:
        """Extract key phrases from body"""
        # Find sentences with action words
        sentences = re.split(r'[.!?]+', body[:1000])  # First 1000 chars only
        key_sentences = []

        for sent in sentences:
            sent = sent.strip()
            if self.patterns['action_words'].search(sent) or '?' in sent:
                if len(sent) < 150 and len(sent) > 10:  # Reasonable length
                    key_sentences.append(sent)
                    if len(key_sentences) >= max_phrases:
                        break

        return key_sentences

    def _extract_highest_amount(self, text: str) -> Optional[float]:
        """Extract highest dollar amount from text"""
        matches = self.patterns['amount'].findall(text)
        if matches:
            amounts = []
            for match in matches:
                try:
                    amount = float(match.replace(',', ''))
                    amounts.append(amount)
                except:
                    continue
            return max(amounts) if amounts else None
        return None

    def _quick_categorize(self, sender: str, subject: str, body: str, date: Any) -> str:
        """Quick categorization hint"""
        age_days = self._calculate_age_days(date)

        # Check for obvious categories
        if self._is_vip_sender(sender):
            return 'VIP'

        if self.patterns['verification'].search(subject):
            if age_days and age_days >= 1:
                return 'EXPIRED_VERIFICATION'
            return 'VERIFICATION'

        if self._is_newsletter(sender, subject, body):
            if age_days and age_days > 30:
                return 'OLD_NEWSLETTER'
            return 'NEWSLETTER'

        sender_type = self._classify_sender_type(sender, body)

        if sender_type == 'TRANSACTION':
            if self.patterns['receipt'].search(subject):
                if age_days and age_days >= 3:
                    return 'OLD_RECEIPT'
                return 'RECENT_RECEIPT'

        if sender_type == 'SOCIAL':
            return 'SOCIAL_NOTIFICATION'

        if sender_type == 'AUTOMATED':
            if age_days and age_days > 180:
                return 'OLD_AUTOMATED'
            return 'AUTOMATED'

        return 'NEEDS_ANALYSIS'

    def _is_vip_sender(self, sender: str) -> bool:
        """Check if sender is VIP"""
        sender_lower = sender.lower()
        return any(vip.lower() in sender_lower for vip in self.vip_patterns)

    def _get_default_signals(self) -> Dict[str, Any]:
        """Get default signals in case of error"""
        return {
            'sender': '',
            'sender_domain': '',
            'sender_type': 'UNKNOWN',
            'subject': '',
            'age_days': None,
            'is_starred': False,
            'labels': [],
            'has_unsubscribe_link': False,
            'is_automated': False,
            'has_future_dates': False,
            'has_action_words': False,
            'action_word_count': 0,
            'is_verification': False,
            'is_receipt': False,
            'is_newsletter': False,
            'first_paragraph': '',
            'key_phrases': [],
            'highest_amount': None,
            'question_count': 0,
            'estimated_category': 'UNKNOWN',
            'confidence_score': 0.0,
            'is_part_of_thread': False,
            'thread_message_count': 1,
            'is_vip_sender': False,
        }

    def format_signals_for_display(self, signals: Dict[str, Any]) -> str:
        """Format signals for human-readable display"""
        lines = []
        lines.append("=== Extracted Email Signals ===")
        lines.append(f"Sender: {signals['sender']} (Type: {signals['sender_type']})")
        lines.append(f"Age: {signals['age_days']} days" if signals['age_days'] else "Age: Unknown")
        lines.append(f"Category Hint: {signals['estimated_category']}")

        flags = []
        if signals['is_starred']:
            flags.append('STARRED')
        if signals['is_vip_sender']:
            flags.append('VIP')
        if signals['has_unsubscribe_link']:
            flags.append('Has Unsubscribe')
        if signals['is_automated']:
            flags.append('Automated')
        if signals['has_action_words']:
            flags.append('Action Words')

        if flags:
            lines.append(f"Flags: {', '.join(flags)}")

        if signals['key_phrases']:
            lines.append("Key Phrases:")
            for phrase in signals['key_phrases']:
                lines.append(f"  - {phrase}")

        return '\n'.join(lines)
