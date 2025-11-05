"""
Smart Email Content Truncation
Intelligently extracts most valuable email content within token budget
"""

import logging
import re
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass

@dataclass
class EmailSection:
    """Parsed email section"""
    subject: str
    sender: str
    date: str
    body_paragraphs: List[str]
    metadata: Dict[str, str]

class SmartEmailTruncator:
    """Intelligent email truncation preserving key information"""

    def __init__(self, max_length: int = 4000):
        """
        Initialize truncator

        Args:
            max_length: Maximum characters for truncated content
        """
        self.max_length = max_length
        self.logger = logging.getLogger(__name__)

        # Action word patterns that indicate important content
        self.action_patterns = re.compile(
            r'\b(please|action required|urgent|deadline|respond|reply|confirm|verify|'
            r'complete|submit|register|rsvp|attend|join|click|download|review|approve|'
            r'reject|accept|decline|update|renew|cancel|unsubscribe)\b',
            re.IGNORECASE
        )

        # Question patterns
        self.question_pattern = re.compile(r'[.!]\s+[^.!?]*\?')

    def truncate_intelligently(self, email_markdown: str, max_length: Optional[int] = None) -> str:
        """
        Extract most valuable parts within length limit

        Args:
            email_markdown: Full email content in markdown format
            max_length: Override default max length

        Returns:
            Intelligently truncated email content
        """
        if max_length is None:
            max_length = self.max_length

        # If already under limit, return as-is
        if len(email_markdown) <= max_length:
            return email_markdown

        try:
            # Parse email into sections
            sections = self._parse_email_sections(email_markdown)

            # Build truncated version prioritizing important content
            truncated = self._build_truncated_email(sections, max_length)

            self.logger.info(f"Truncated email from {len(email_markdown)} to {len(truncated)} chars")
            return truncated

        except Exception as e:
            self.logger.error(f"Error in smart truncation: {e}, falling back to simple truncation")
            return email_markdown[:max_length] + "\n\n[...truncated...]"

    def _parse_email_sections(self, markdown: str) -> EmailSection:
        """Parse markdown email into structured sections"""
        lines = markdown.split('\n')

        subject = ''
        sender = ''
        date = ''
        metadata = {}
        body_start_idx = 0

        # Extract header information
        for i, line in enumerate(lines):
            # Subject is typically the first # heading
            if line.startswith('# ') and not subject:
                subject = line[2:].strip()

            # Look for Email Details section
            elif line.startswith('## Email Details'):
                # Next few lines contain metadata
                for j in range(i+1, min(i+10, len(lines))):
                    if lines[j].startswith('- **From:**'):
                        sender = lines[j].replace('- **From:**', '').strip()
                    elif lines[j].startswith('- **Date:**'):
                        date = lines[j].replace('- **Date:**', '').strip()
                    elif lines[j].startswith('- **To:**'):
                        metadata['to'] = lines[j].replace('- **To:**', '').strip()
                    elif lines[j].startswith('## Email Content'):
                        body_start_idx = j + 1
                        break

        # Extract body paragraphs
        body_text = '\n'.join(lines[body_start_idx:])
        body_paragraphs = [p.strip() for p in body_text.split('\n\n') if p.strip()]

        return EmailSection(
            subject=subject,
            sender=sender,
            date=date,
            body_paragraphs=body_paragraphs,
            metadata=metadata
        )

    def _build_truncated_email(self, sections: EmailSection, max_length: int) -> str:
        """Build truncated email prioritizing important content"""

        # Reserve space for critical metadata (always included)
        header_parts = [
            f"# {sections.subject}",
            "",
            "## Email Details",
            f"- **From:** {sections.sender}",
            f"- **Date:** {sections.date}",
        ]

        if 'to' in sections.metadata:
            header_parts.append(f"- **To:** {sections.metadata['to']}")

        header_parts.append("")
        header_parts.append("## Email Content")
        header_parts.append("")

        header_text = '\n'.join(header_parts)
        header_length = len(header_text)

        # Reserve space for truncation notice
        truncation_notice = "\n\n[...content truncated for analysis...]"
        reserved_length = header_length + len(truncation_notice) + 50  # +50 buffer

        # Calculate budget for body content
        body_budget = max_length - reserved_length

        if body_budget < 100:
            # Not enough space, just return header + first 100 chars
            self.logger.warning("Extremely limited space for body content")
            return header_text + sections.body_paragraphs[0][:100] + truncation_notice

        # Extract valuable body content
        valuable_content = self._extract_valuable_content(
            sections.body_paragraphs,
            body_budget
        )

        # Assemble final email
        final_parts = header_parts + [valuable_content]

        if len(valuable_content) < sum(len(p) for p in sections.body_paragraphs):
            final_parts.append(truncation_notice)

        return '\n'.join(final_parts)

    def _extract_valuable_content(self, paragraphs: List[str], budget: int) -> str:
        """
        Extract most valuable paragraphs/sentences within budget

        Priority order:
        1. First paragraph (sets context)
        2. Action items and questions
        3. Last paragraph (conclusion/CTA)
        4. Middle content if space remains
        """
        if not paragraphs:
            return ""

        valuable_parts = []
        total_length = 0

        # Priority 1: First paragraph (context setting)
        if paragraphs and len(paragraphs[0]) < budget * 0.4:
            first_para = paragraphs[0]
            valuable_parts.append(('FIRST', first_para))
            total_length += len(first_para) + 2  # +2 for newlines

        # Priority 2: Extract action sentences and questions from all paragraphs
        action_sentences = []
        for para in paragraphs:
            # Find action sentences
            sentences = self._split_sentences(para)
            for sent in sentences:
                if self.action_patterns.search(sent) or '?' in sent:
                    if len(sent) < 300:  # Keep reasonable length
                        action_sentences.append(sent)

        # Add action sentences if they fit
        for sent in action_sentences[:5]:  # Max 5 action items
            sent_length = len(sent) + 2
            if total_length + sent_length < budget * 0.7:
                valuable_parts.append(('ACTION', sent))
                total_length += sent_length

        # Priority 3: Last paragraph (conclusion/CTA) if different from first
        if len(paragraphs) > 1:
            last_para = paragraphs[-1]
            if last_para != paragraphs[0] and len(last_para) < budget * 0.3:
                last_length = len(last_para) + 2
                if total_length + last_length < budget:
                    valuable_parts.append(('LAST', last_para))
                    total_length += last_length

        # Priority 4: Fill remaining space with middle content if available
        remaining_budget = budget - total_length
        if remaining_budget > 200 and len(paragraphs) > 2:
            middle_paras = paragraphs[1:-1]
            for para in middle_paras:
                para_length = len(para) + 2
                if total_length + para_length < budget:
                    valuable_parts.append(('MIDDLE', para))
                    total_length += para_length
                else:
                    # Can't fit full paragraph, try to fit partial
                    if remaining_budget > 100:
                        partial = para[:remaining_budget-50]
                        valuable_parts.append(('MIDDLE_PARTIAL', partial))
                    break

        # Assemble content in logical order
        return self._assemble_valuable_parts(valuable_parts)

    def _assemble_valuable_parts(self, parts: List[Tuple[str, str]]) -> str:
        """Assemble valuable parts in logical reading order"""
        # Group by type
        first_parts = [p[1] for p in parts if p[0] == 'FIRST']
        action_parts = [p[1] for p in parts if p[0] == 'ACTION']
        middle_parts = [p[1] for p in parts if p[0] in ('MIDDLE', 'MIDDLE_PARTIAL')]
        last_parts = [p[1] for p in parts if p[0] == 'LAST']

        assembled = []

        # First paragraph
        if first_parts:
            assembled.extend(first_parts)

        # Middle content
        if middle_parts:
            assembled.extend(middle_parts)

        # Action items (highlighted)
        if action_parts:
            assembled.append("\n**Key Action Items/Questions:**")
            for action in action_parts:
                assembled.append(f"- {action}")

        # Last paragraph
        if last_parts:
            if action_parts:  # Add separator if we had action items
                assembled.append("")
            assembled.extend(last_parts)

        return '\n\n'.join(assembled)

    def _split_sentences(self, text: str) -> List[str]:
        """Split text into sentences (basic implementation)"""
        # Simple sentence splitting
        sentences = re.split(r'[.!?]+\s+', text)
        return [s.strip() for s in sentences if s.strip()]

    def _is_action_sentence(self, sentence: str) -> bool:
        """Check if sentence contains action words or is a question"""
        return bool(self.action_patterns.search(sentence)) or '?' in sentence

    def get_stats(self, original_length: int, truncated_length: int) -> Dict[str, any]:
        """Get truncation statistics"""
        return {
            'original_length': original_length,
            'truncated_length': truncated_length,
            'reduction_percent': round((1 - truncated_length/original_length) * 100, 2),
            'chars_saved': original_length - truncated_length
        }
