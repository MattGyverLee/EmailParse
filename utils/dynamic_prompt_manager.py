"""
Dynamic Prompt Management
Builds targeted prompts based on email signals to reduce context size
"""

import logging
from pathlib import Path
from typing import Dict, Any, List

class DynamicPromptManager:
    """Manages dynamic prompt selection based on email characteristics"""

    def __init__(self, prompts_dir: Path = None):
        """
        Initialize dynamic prompt manager

        Args:
            prompts_dir: Directory containing prompt files
        """
        self.logger = logging.getLogger(__name__)

        if prompts_dir is None:
            # Default to prompts directory in project root
            project_root = Path(__file__).parent.parent
            prompts_dir = project_root / 'prompts'

        self.prompts_dir = Path(prompts_dir)
        self.categories_dir = self.prompts_dir / 'categories'

        # Load core prompt (always included)
        self.core_prompt = self._load_prompt_file(self.prompts_dir / 'core_prompt.md')

        # Load category-specific prompts
        self.category_prompts = {
            'MARKETING': self._load_prompt_file(self.categories_dir / 'marketing.md'),
            'TRANSACTION': self._load_prompt_file(self.categories_dir / 'transaction.md'),
            'AUTOMATED': self._load_prompt_file(self.categories_dir / 'automated.md'),
            'PERSONAL': self._load_prompt_file(self.categories_dir / 'personal.md'),
        }

        self.logger.info(f"Loaded dynamic prompts from {self.prompts_dir}")

    def _load_prompt_file(self, filepath: Path) -> str:
        """Load a prompt file"""
        try:
            if filepath.exists():
                return filepath.read_text(encoding='utf-8')
            else:
                self.logger.warning(f"Prompt file not found: {filepath}")
                return ""
        except Exception as e:
            self.logger.error(f"Error loading prompt file {filepath}: {e}")
            return ""

    def build_targeted_prompt(self, signals: Dict[str, Any]) -> str:
        """
        Build minimal prompt based on email signals

        Args:
            signals: Extracted email signals

        Returns:
            Targeted prompt string
        """
        prompt_parts = []

        # Always include core prompt
        prompt_parts.append(self.core_prompt)

        # Select relevant category prompts based on signals
        relevant_categories = self._select_relevant_categories(signals)

        for category in relevant_categories:
            if category in self.category_prompts:
                prompt_parts.append(self.category_prompts[category])

        # Add signal-specific guidance
        signal_guidance = self._build_signal_guidance(signals)
        if signal_guidance:
            prompt_parts.append(signal_guidance)

        # Join all parts
        full_prompt = '\n\n---\n\n'.join(prompt_parts)

        self.logger.debug(f"Built targeted prompt ({len(full_prompt)} chars) with categories: {relevant_categories}")

        return full_prompt

    def _select_relevant_categories(self, signals: Dict[str, Any]) -> List[str]:
        """
        Select relevant category prompts based on signals

        Args:
            signals: Extracted email signals

        Returns:
            List of relevant category names
        """
        relevant = []

        sender_type = signals.get('sender_type', 'PERSONAL')
        estimated_category = signals.get('estimated_category', '')

        # Map sender type to prompt category
        type_mapping = {
            'TRANSACTION': 'TRANSACTION',
            'MARKETING': 'MARKETING',
            'AUTOMATED': 'AUTOMATED',
            'SOCIAL': 'MARKETING',  # Social notifications use marketing rules
            'NOTIFICATION': 'AUTOMATED',
            'VIP': 'PERSONAL',
            'PERSONAL': 'PERSONAL',
        }

        primary_category = type_mapping.get(sender_type, 'PERSONAL')
        relevant.append(primary_category)

        # Add additional categories based on signals

        # If it's a receipt, include transaction rules
        if signals.get('is_receipt') and 'TRANSACTION' not in relevant:
            relevant.append('TRANSACTION')

        # If it's a newsletter, include marketing rules
        if signals.get('is_newsletter') and 'MARKETING' not in relevant:
            relevant.append('MARKETING')

        # If it's automated/verification, include automated rules
        if (signals.get('is_automated') or signals.get('is_verification')) and 'AUTOMATED' not in relevant:
            relevant.append('AUTOMATED')

        # VIP senders always get personal rules
        if signals.get('is_vip_sender') and 'PERSONAL' not in relevant:
            relevant.insert(0, 'PERSONAL')  # Insert at beginning for priority

        return relevant

    def _build_signal_guidance(self, signals: Dict[str, Any]) -> str:
        """
        Build additional guidance based on specific signals

        Args:
            signals: Extracted email signals

        Returns:
            Signal-specific guidance string
        """
        guidance_parts = []
        guidance_parts.append("## Email-Specific Context")

        age_days = signals.get('age_days')
        if age_days is not None:
            guidance_parts.append(f"- **Email Age**: {age_days} days old")

            if age_days > 180:
                guidance_parts.append("  - ⚠️ Very old email - consider if still relevant")
            elif age_days > 30:
                guidance_parts.append("  - Email is over a month old - evaluate current relevance")

        sender_type = signals.get('sender_type', 'UNKNOWN')
        guidance_parts.append(f"- **Sender Type**: {sender_type}")

        # Add flags
        flags = []
        if signals.get('is_starred'):
            flags.append('STARRED (should keep)')
        if signals.get('is_vip_sender'):
            flags.append('VIP SENDER (should keep)')
        if signals.get('has_unsubscribe_link'):
            flags.append('Has unsubscribe link (likely marketing)')
        if signals.get('is_automated'):
            flags.append('Automated sender')
        if signals.get('is_verification'):
            flags.append('Verification/password reset')
        if signals.get('has_action_words'):
            flags.append('Contains action words')

        if flags:
            guidance_parts.append("- **Flags**: " + ', '.join(flags))

        # Add key content hints
        if signals.get('key_phrases'):
            guidance_parts.append("- **Key Phrases Detected**:")
            for phrase in signals.get('key_phrases', [])[:3]:
                guidance_parts.append(f"  - \"{phrase}\"")

        highest_amount = signals.get('highest_amount')
        if highest_amount:
            guidance_parts.append(f"- **Highest Amount Mentioned**: ${highest_amount:.2f}")
            if highest_amount > 100:
                guidance_parts.append("  - High-value transaction - receipt should be kept longer")

        # Thread context
        if signals.get('is_part_of_thread'):
            guidance_parts.append(f"- **Thread**: Part of conversation ({signals.get('thread_message_count', 1)} messages)")

        return '\n'.join(guidance_parts)

    def build_signal_based_prompt(self, signals: Dict[str, Any]) -> str:
        """
        Build compact signal-based prompt (alternative to full email content)

        This format sends signals instead of full email text for maximum efficiency

        Args:
            signals: Extracted email signals

        Returns:
            Compact signal summary for LLM
        """
        parts = []

        parts.append("# Email Analysis Request")
        parts.append("")
        parts.append("Analyze this email based on the extracted signals below:")
        parts.append("")

        # Core information
        parts.append("## Core Information")
        parts.append(f"**Subject**: {signals.get('subject', 'N/A')}")
        parts.append(f"**From**: {signals.get('sender', 'N/A')}")
        parts.append(f"**Sender Type**: {signals.get('sender_type', 'UNKNOWN')}")
        parts.append(f"**Age**: {signals.get('age_days', 'Unknown')} days")
        parts.append("")

        # Content signals
        parts.append("## Content Signals")
        parts.append(f"- Newsletter: {'Yes' if signals.get('is_newsletter') else 'No'}")
        parts.append(f"- Receipt/Transaction: {'Yes' if signals.get('is_receipt') else 'No'}")
        parts.append(f"- Automated: {'Yes' if signals.get('is_automated') else 'No'}")
        parts.append(f"- Has Unsubscribe Link: {'Yes' if signals.get('has_unsubscribe_link') else 'No'}")
        parts.append(f"- Action Words: {'Yes' if signals.get('has_action_words') else 'No'}")
        parts.append(f"- Has Future Dates: {'Yes' if signals.get('has_future_dates') else 'No'}")
        parts.append(f"- Questions Asked: {signals.get('question_count', 0)}")
        parts.append("")

        # Important flags
        if signals.get('is_starred') or signals.get('is_vip_sender'):
            parts.append("## 🚨 Important Flags")
            if signals.get('is_starred'):
                parts.append("- ⭐ **STARRED** by user")
            if signals.get('is_vip_sender'):
                parts.append("- 👤 **VIP SENDER** (always keep)")
            parts.append("")

        # Content preview
        if signals.get('first_paragraph'):
            parts.append("## First Paragraph Preview")
            parts.append(signals['first_paragraph'])
            parts.append("")

        # Key phrases
        if signals.get('key_phrases'):
            parts.append("## Key Action Phrases Detected")
            for phrase in signals['key_phrases']:
                parts.append(f"- {phrase}")
            parts.append("")

        # Financial info
        if signals.get('highest_amount'):
            parts.append("## Financial Information")
            parts.append(f"Highest amount mentioned: ${signals['highest_amount']:.2f}")
            parts.append("")

        # Estimated category
        parts.append("## Pre-Analysis Hint")
        parts.append(f"Estimated Category: {signals.get('estimated_category', 'NEEDS_ANALYSIS')}")
        parts.append("")

        return '\n'.join(parts)

    def get_stats(self) -> Dict[str, Any]:
        """Get prompt manager statistics"""
        return {
            'core_prompt_length': len(self.core_prompt),
            'category_prompts': {
                name: len(content)
                for name, content in self.category_prompts.items()
            },
            'total_categories': len(self.category_prompts),
            'prompts_dir': str(self.prompts_dir),
        }
