"""
Thread Summarization System
Compresses email thread context for efficient LLM analysis
"""

import logging
import re
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime
from dataclasses import dataclass
from collections import Counter

@dataclass
class ThreadSummary:
    """Compact thread summary for LLM analysis"""
    thread_id: str
    subject: str
    message_count: int
    participants: List[str]
    date_range: Tuple[str, str]

    # Compressed content
    topic_summary: str
    progression_summary: str
    latest_message: str
    action_items: List[str]
    key_questions: List[str]

    # Metadata
    has_starred: bool
    total_original_length: int
    summary_length: int
    compression_ratio: float

class ThreadSummarizer:
    """Compress thread context for LLM analysis"""

    def __init__(self):
        self.logger = logging.getLogger(__name__)

        # Action word patterns
        self.action_pattern = re.compile(
            r'\b(please|action required|urgent|deadline|respond|reply|confirm|verify|'
            r'complete|submit|register|rsvp|attend|review|approve|accept|update|'
            r'need|required|must|should|todo|task)\b',
            re.IGNORECASE
        )

        # Question detection
        self.question_pattern = re.compile(r'[^.!?]*\?[^?]*')

    def summarize_thread(self, thread_messages: List[Dict[str, Any]]) -> ThreadSummary:
        """
        Create compact thread summary

        Args:
            thread_messages: List of message dicts with id, subject, sender, date, body, markdown

        Returns:
            ThreadSummary with compressed context
        """
        if not thread_messages:
            raise ValueError("Cannot summarize empty thread")

        try:
            # Extract basic metadata
            thread_id = thread_messages[0].get('thread_id', 'unknown')
            subject = thread_messages[0].get('subject', 'No Subject')

            participants = self._extract_participants(thread_messages)
            date_range = self._get_date_range(thread_messages)
            has_starred = any(msg.get('is_starred', False) for msg in thread_messages)

            # Calculate original size
            total_original = sum(len(msg.get('markdown', msg.get('body', '')))
                               for msg in thread_messages)

            # Generate compressed components
            topic = self._extract_topic(thread_messages)
            progression = self._create_progression_summary(thread_messages)
            latest = self._format_latest_message(thread_messages[-1])
            actions = self._extract_action_items(thread_messages)
            questions = self._extract_questions(thread_messages)

            # Build full summary text
            summary_text = self._build_summary_text(
                subject, participants, date_range, topic,
                progression, latest, actions, questions, has_starred
            )

            summary_length = len(summary_text)
            compression = (1 - summary_length / total_original) if total_original > 0 else 0

            self.logger.info(
                f"Thread summary: {total_original}→{summary_length} chars "
                f"({compression*100:.1f}% compression), {len(thread_messages)} messages"
            )

            return ThreadSummary(
                thread_id=thread_id,
                subject=subject,
                message_count=len(thread_messages),
                participants=participants,
                date_range=date_range,
                topic_summary=topic,
                progression_summary=progression,
                latest_message=latest,
                action_items=actions,
                key_questions=questions,
                has_starred=has_starred,
                total_original_length=total_original,
                summary_length=summary_length,
                compression_ratio=compression
            )

        except Exception as e:
            self.logger.error(f"Failed to summarize thread: {e}", exc_info=True)
            raise

    def _extract_participants(self, messages: List[Dict[str, Any]]) -> List[str]:
        """Extract unique participants from thread"""
        participants = set()

        for msg in messages:
            sender = msg.get('from', '')
            if sender:
                # Extract just the email or name part
                if '<' in sender:
                    # "Name <email@domain.com>" format
                    email = sender.split('<')[1].split('>')[0]
                else:
                    email = sender

                # Use just the local part for brevity
                local = email.split('@')[0]
                participants.add(local)

        return sorted(list(participants))

    def _get_date_range(self, messages: List[Dict[str, Any]]) -> Tuple[str, str]:
        """Get date range of thread"""
        dates = []

        for msg in messages:
            date_val = msg.get('date')
            if date_val:
                try:
                    if isinstance(date_val, str):
                        date_obj = datetime.fromisoformat(date_val.replace('Z', '+00:00'))
                    elif isinstance(date_val, datetime):
                        date_obj = date_val
                    else:
                        continue
                    dates.append(date_obj)
                except:
                    continue

        if dates:
            min_date = min(dates).strftime('%Y-%m-%d')
            max_date = max(dates).strftime('%Y-%m-%d')
            return (min_date, max_date)

        return ('Unknown', 'Unknown')

    def _extract_topic(self, messages: List[Dict[str, Any]]) -> str:
        """Extract main topic/theme from thread"""
        # Use subject and first message body
        subject = messages[0].get('subject', '')
        first_body = messages[0].get('body', messages[0].get('markdown', ''))

        # Clean subject (remove Re:, Fwd:, etc.)
        clean_subject = re.sub(r'^(Re|Fwd|RE|FW|FWD):\s*', '', subject, flags=re.IGNORECASE)

        # Get first few sentences of first message
        sentences = first_body.split('.')[:2]
        first_content = '. '.join(sent.strip() for sent in sentences if sent.strip())[:200]

        if first_content:
            return f"{clean_subject}: {first_content}"
        else:
            return clean_subject

    def _create_progression_summary(self, messages: List[Dict[str, Any]]) -> str:
        """Create one-line summary per message showing thread progression"""
        summaries = []

        # Show last 5 messages only for long threads
        display_messages = messages[-5:] if len(messages) > 5 else messages

        for i, msg in enumerate(display_messages, 1):
            sender = msg.get('from', 'Unknown').split('@')[0].split('<')[-1]
            date = msg.get('date', '')

            # Format date
            try:
                if isinstance(date, str):
                    date_obj = datetime.fromisoformat(date.replace('Z', '+00:00'))
                    date_str = date_obj.strftime('%b %d')
                elif isinstance(date, datetime):
                    date_str = date.strftime('%b %d')
                else:
                    date_str = 'Date?'
            except:
                date_str = 'Date?'

            # Get first line of body
            body = msg.get('body', msg.get('markdown', ''))
            first_line = body.split('\n')[0].strip()[:50]

            # Mark starred
            starred = '⭐ ' if msg.get('is_starred') else ''

            summaries.append(f"{i}. {starred}{sender} ({date_str}): {first_line}...")

        if len(messages) > 5:
            prefix = f"[Showing last 5 of {len(messages)} messages]\n"
            return prefix + '\n'.join(summaries)

        return '\n'.join(summaries)

    def _format_latest_message(self, message: Dict[str, Any]) -> str:
        """Format the latest message in the thread"""
        sender = message.get('from', 'Unknown')
        date = message.get('date', 'Unknown date')
        body = message.get('body', message.get('markdown', ''))

        # Format date
        try:
            if isinstance(date, str):
                date_obj = datetime.fromisoformat(date.replace('Z', '+00:00'))
                date_str = date_obj.strftime('%Y-%m-%d %H:%M')
            elif isinstance(date, datetime):
                date_str = date.strftime('%Y-%m-%d %H:%M')
            else:
                date_str = str(date)
        except:
            date_str = str(date)

        # Get meaningful content (skip quoted replies)
        lines = body.split('\n')
        content_lines = []

        for line in lines:
            # Skip quoted lines
            if line.startswith('>') or line.startswith('On '):
                continue
            if line.strip():
                content_lines.append(line.strip())
            if len(content_lines) >= 5:  # Max 5 lines
                break

        content = '\n'.join(content_lines)[:500]  # Max 500 chars

        return f"**From:** {sender}\n**Date:** {date_str}\n\n{content}"

    def _extract_action_items(self, messages: List[Dict[str, Any]]) -> List[str]:
        """Extract action items from thread"""
        actions = []

        for msg in messages[-3:]:  # Last 3 messages only
            body = msg.get('body', msg.get('markdown', ''))

            # Find sentences with action words
            sentences = re.split(r'[.!?]+', body)

            for sent in sentences:
                sent = sent.strip()
                if self.action_pattern.search(sent) and len(sent) > 20 and len(sent) < 200:
                    actions.append(sent)
                    if len(actions) >= 5:  # Max 5 action items
                        return actions

        return actions

    def _extract_questions(self, messages: List[Dict[str, Any]]) -> List[str]:
        """Extract questions from thread"""
        questions = []

        for msg in messages[-3:]:  # Last 3 messages only
            body = msg.get('body', msg.get('markdown', ''))

            # Find questions
            question_matches = self.question_pattern.findall(body)

            for q in question_matches:
                q = q.strip()
                if len(q) > 10 and len(q) < 200:
                    questions.append(q)
                    if len(questions) >= 3:  # Max 3 questions
                        return questions

        return questions

    def _build_summary_text(self, subject: str, participants: List[str],
                           date_range: Tuple[str, str], topic: str,
                           progression: str, latest: str,
                           actions: List[str], questions: List[str],
                           has_starred: bool) -> str:
        """Build formatted summary text"""
        parts = []

        parts.append("# Email Thread Summary")
        parts.append("")

        parts.append("## Thread Overview")
        parts.append(f"**Subject:** {subject}")
        parts.append(f"**Participants:** {', '.join(participants)}")
        parts.append(f"**Date Range:** {date_range[0]} to {date_range[1]}")

        if has_starred:
            parts.append("**⭐ Contains Starred Messages** (thread should likely be kept)")

        parts.append("")

        parts.append("## Topic")
        parts.append(topic)
        parts.append("")

        parts.append("## Thread Progression")
        parts.append(progression)
        parts.append("")

        parts.append("## Latest Message")
        parts.append(latest)
        parts.append("")

        if actions:
            parts.append("## Action Items Detected")
            for i, action in enumerate(actions, 1):
                parts.append(f"{i}. {action}")
            parts.append("")

        if questions:
            parts.append("## Questions Asked")
            for i, question in enumerate(questions, 1):
                parts.append(f"{i}. {question}")
            parts.append("")

        return '\n'.join(parts)

    def format_for_llm(self, summary: ThreadSummary) -> str:
        """Format thread summary for LLM consumption"""
        return self._build_summary_text(
            summary.subject,
            summary.participants,
            summary.date_range,
            summary.topic_summary,
            summary.progression_summary,
            summary.latest_message,
            summary.action_items,
            summary.key_questions,
            summary.has_starred
        )
