"""
Progressive Thread Analysis System
Starts with summary, provides full detail only if needed
"""

import logging
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum

from core.thread_summarizer import ThreadSummarizer, ThreadSummary
from clients.signal_extractor import EmailSignalExtractor

class DetailLevel(Enum):
    """Level of detail for thread analysis"""
    SUMMARY_ONLY = "summary"      # Just thread summary
    LATEST_ONLY = "latest"        # Summary + latest message full
    SELECTIVE = "selective"        # Summary + key messages
    FULL = "full"                 # All messages in full

@dataclass
class ThreadSignals:
    """Signals extracted from entire thread"""
    thread_id: str
    message_count: int
    participant_count: int

    # Aggregate signals
    has_starred_messages: bool
    has_vip_sender: bool
    thread_age_days: int
    latest_message_age_days: int

    # Content signals
    total_action_items: int
    total_questions: int
    has_attachments: bool

    # Category hints
    all_same_category: bool
    dominant_category: str
    confidence_score: float

    # Decision hint
    quick_decision: Optional[str]  # KEEP, JUNK-CANDIDATE, or None

class ProgressiveThreadAnalyzer:
    """Analyzes threads progressively, starting with minimal detail"""

    def __init__(self, lm_client, enable_progressive: bool = True):
        """
        Initialize progressive analyzer

        Args:
            lm_client: LM Studio client for LLM calls
            enable_progressive: If False, always uses full detail (for comparison)
        """
        self.lm_client = lm_client
        self.enable_progressive = enable_progressive
        self.logger = logging.getLogger(__name__)

        self.summarizer = ThreadSummarizer()
        self.signal_extractor = EmailSignalExtractor()

    def analyze_thread(self, thread_messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Analyze thread using progressive detail approach

        Args:
            thread_messages: List of message dictionaries

        Returns:
            Analysis result with decision and reasoning
        """
        if not thread_messages:
            raise ValueError("Cannot analyze empty thread")

        try:
            # Step 1: Extract thread-level signals
            thread_signals = self._extract_thread_signals(thread_messages)

            # Step 2: Check if we can make quick decision from signals alone
            if thread_signals.quick_decision:
                self.logger.info(
                    f"Thread {thread_signals.thread_id} decided from signals: "
                    f"{thread_signals.quick_decision}"
                )
                return self._create_signal_based_result(thread_signals)

            # Step 3: Progressive analysis based on signals
            if not self.enable_progressive:
                detail_level = DetailLevel.FULL
            else:
                detail_level = self._determine_detail_level(thread_signals)

            self.logger.info(
                f"Analyzing thread {thread_signals.thread_id} with detail level: {detail_level.value}"
            )

            # Step 4: Analyze with appropriate detail level
            if detail_level == DetailLevel.SUMMARY_ONLY:
                return self._analyze_with_summary(thread_messages, thread_signals)
            elif detail_level == DetailLevel.LATEST_ONLY:
                return self._analyze_with_latest(thread_messages, thread_signals)
            elif detail_level == DetailLevel.SELECTIVE:
                return self._analyze_selective(thread_messages, thread_signals)
            else:  # FULL
                return self._analyze_full_detail(thread_messages, thread_signals)

        except Exception as e:
            self.logger.error(f"Failed to analyze thread: {e}", exc_info=True)
            return self._create_error_result(str(e))

    def _extract_thread_signals(self, messages: List[Dict[str, Any]]) -> ThreadSignals:
        """Extract high-level signals from entire thread"""

        # Extract signals from each message
        message_signals = [self.signal_extractor.extract_signals(msg) for msg in messages]

        # Check for starred or VIP
        has_starred = any(signals['is_starred'] for signals in message_signals)
        has_vip = any(signals['is_vip_sender'] for signals in message_signals)

        # Age calculations
        ages = [s['age_days'] for s in message_signals if s['age_days'] is not None]
        thread_age = max(ages) if ages else None
        latest_age = min(ages) if ages else None

        # Content signals
        total_actions = sum(s['action_word_count'] for s in message_signals)
        total_questions = sum(s['question_count'] for s in message_signals)

        # Category analysis
        categories = [s['estimated_category'] for s in message_signals]
        category_counts = {}
        for cat in categories:
            category_counts[cat] = category_counts.get(cat, 0) + 1

        dominant_cat = max(category_counts.items(), key=lambda x: x[1])[0] if category_counts else 'UNKNOWN'
        all_same = len(set(categories)) == 1

        # Determine quick decision
        quick_decision = None
        confidence = 0.5

        if has_starred:
            quick_decision = 'KEEP'
            confidence = 1.0
        elif has_vip:
            quick_decision = 'KEEP'
            confidence = 1.0
        elif all_same and dominant_cat in ['OLD_NEWSLETTER', 'EXPIRED_VERIFICATION', 'OLD_AUTOMATED']:
            quick_decision = 'JUNK-CANDIDATE'
            confidence = 0.85
        elif thread_age and thread_age > 180 and dominant_cat in ['AUTOMATED', 'SOCIAL_NOTIFICATION']:
            quick_decision = 'JUNK-CANDIDATE'
            confidence = 0.8

        participants = set()
        for msg in messages:
            sender = msg.get('from', '')
            if '@' in sender:
                participants.add(sender.split('@')[0])

        return ThreadSignals(
            thread_id=messages[0].get('thread_id', 'unknown'),
            message_count=len(messages),
            participant_count=len(participants),
            has_starred_messages=has_starred,
            has_vip_sender=has_vip,
            thread_age_days=thread_age or 0,
            latest_message_age_days=latest_age or 0,
            total_action_items=total_actions,
            total_questions=total_questions,
            has_attachments=any(msg.get('has_attachments', False) for msg in messages),
            all_same_category=all_same,
            dominant_category=dominant_cat,
            confidence_score=confidence,
            quick_decision=quick_decision
        )

    def _determine_detail_level(self, signals: ThreadSignals) -> DetailLevel:
        """Determine how much detail LLM needs"""

        # For very clear-cut cases, summary is enough
        if signals.all_same_category and signals.confidence_score > 0.8:
            return DetailLevel.SUMMARY_ONLY

        # For recent active threads with questions/actions, need latest message
        if signals.latest_message_age_days < 7 and (signals.total_action_items > 0 or signals.total_questions > 0):
            return DetailLevel.LATEST_ONLY

        # For short threads (<=3 messages), full detail is fine
        if signals.message_count <= 3:
            return DetailLevel.FULL

        # For mixed threads, need selective messages
        if not signals.all_same_category:
            return DetailLevel.SELECTIVE

        # Default to summary
        return DetailLevel.SUMMARY_ONLY

    def _analyze_with_summary(self, messages: List[Dict[str, Any]],
                             signals: ThreadSignals) -> Dict[str, Any]:
        """Analyze using only thread summary"""
        summary = self.summarizer.summarize_thread(messages)
        summary_text = self.summarizer.format_for_llm(summary)

        self.logger.info(
            f"Summary-only analysis: {summary.total_original_length}→{summary.summary_length} chars "
            f"({summary.compression_ratio*100:.1f}% compression)"
        )

        # Build prompt for summary analysis
        analysis_prompt = f"""
Analyze this email thread based on the summary below.

## Task
Determine if this entire thread should be KEPT or marked as JUNK-CANDIDATE.

## Thread Summary
{summary_text}

## Additional Context
- Total messages: {signals.message_count}
- Participants: {signals.participant_count}
- Thread age: {signals.thread_age_days} days
- Dominant category: {signals.dominant_category}

Respond in JSON format with: recommendation, category, confidence, reasoning, key_factors
"""

        # Call LLM with summary
        result = self._call_llm(analysis_prompt)

        if result:
            result['detail_level'] = DetailLevel.SUMMARY_ONLY.value
            result['context_size'] = len(summary_text)
            result['compression_ratio'] = summary.compression_ratio

        return result

    def _analyze_with_latest(self, messages: List[Dict[str, Any]],
                           signals: ThreadSignals) -> Dict[str, Any]:
        """Analyze using summary + latest message"""
        summary = self.summarizer.summarize_thread(messages)

        # Summary already includes latest, so just use it
        summary_text = self.summarizer.format_for_llm(summary)

        self.logger.info(
            f"Summary + latest analysis: {summary.summary_length} chars"
        )

        analysis_prompt = f"""
Analyze this email thread with focus on the latest message.

{summary_text}

The latest message is the most recent activity. Evaluate if this thread should be kept or deleted.

Respond in JSON format with: recommendation, category, confidence, reasoning, key_factors
"""

        result = self._call_llm(analysis_prompt)

        if result:
            result['detail_level'] = DetailLevel.LATEST_ONLY.value
            result['context_size'] = len(summary_text)

        return result

    def _analyze_selective(self, messages: List[Dict[str, Any]],
                          signals: ThreadSignals) -> Dict[str, Any]:
        """Analyze with summary + selective full messages"""
        summary = self.summarizer.summarize_thread(messages)
        summary_text = self.summarizer.format_for_llm(summary)

        # Select key messages to include in full
        # Include: first, last, starred, and messages with high action word count
        message_signals = [self.signal_extractor.extract_signals(msg) for msg in messages]

        selected_indices = set([0, len(messages)-1])  # First and last

        # Add starred messages
        for i, signals_i in enumerate(message_signals):
            if signals_i['is_starred']:
                selected_indices.add(i)

        # Add messages with many action words (top 2)
        action_scores = [(i, s['action_word_count']) for i, s in enumerate(message_signals)]
        top_action = sorted(action_scores, key=lambda x: x[1], reverse=True)[:2]
        for i, _ in top_action:
            selected_indices.add(i)

        # Build selective context
        selected_messages = []
        for i in sorted(selected_indices):
            msg_body = messages[i].get('markdown', messages[i].get('body', ''))[:800]  # Truncate each
            selected_messages.append(f"### Message {i+1}\n{msg_body}")

        selective_context = '\n\n'.join(selected_messages)
        full_context = f"{summary_text}\n\n## Key Messages (Full Text)\n{selective_context}"

        self.logger.info(
            f"Selective analysis: {len(full_context)} chars, "
            f"{len(selected_indices)}/{len(messages)} messages"
        )

        analysis_prompt = f"""
Analyze this email thread with summary and selected key messages.

{full_context}

Determine if this thread should be kept or deleted based on the summary and key messages provided.

Respond in JSON format with: recommendation, category, confidence, reasoning, key_factors
"""

        result = self._call_llm(analysis_prompt)

        if result:
            result['detail_level'] = DetailLevel.SELECTIVE.value
            result['context_size'] = len(full_context)
            result['messages_analyzed'] = f"{len(selected_indices)}/{len(messages)}"

        return result

    def _analyze_full_detail(self, messages: List[Dict[str, Any]],
                           signals: ThreadSignals) -> Dict[str, Any]:
        """Analyze with all messages in full (fallback/comparison mode)"""
        # Build full thread context
        full_messages = []

        for i, msg in enumerate(messages, 1):
            msg_text = msg.get('markdown', msg.get('body', ''))
            full_messages.append(f"### Message {i}\n{msg_text[:1000]}")  # Truncate each to 1000 chars

        full_context = '\n\n'.join(full_messages)

        self.logger.info(f"Full detail analysis: {len(full_context)} chars, all {len(messages)} messages")

        analysis_prompt = f"""
Analyze this complete email thread.

## Thread Info
- Messages: {signals.message_count}
- Participants: {signals.participant_count}
- Age: {signals.thread_age_days} days

## All Messages
{full_context}

Determine if this thread should be kept or deleted.

Respond in JSON format with: recommendation, category, confidence, reasoning, key_factors
"""

        result = self._call_llm(analysis_prompt)

        if result:
            result['detail_level'] = DetailLevel.FULL.value
            result['context_size'] = len(full_context)

        return result

    def _call_llm(self, prompt: str) -> Dict[str, Any]:
        """Call LLM with the constructed prompt"""
        try:
            # Use a simple system message
            response = self.lm_client.analyze_email(
                email_markdown="",  # Empty since we include everything in prompt
                prompt_template=prompt
            )

            if response:
                return response
            else:
                self.logger.error("LLM returned no response")
                return self._create_error_result("LLM returned no response")

        except Exception as e:
            self.logger.error(f"LLM call failed: {e}")
            return self._create_error_result(f"LLM call failed: {e}")

    def _create_signal_based_result(self, signals: ThreadSignals) -> Dict[str, Any]:
        """Create result based on signals alone (no LLM needed)"""
        if signals.has_starred_messages:
            reasoning = "Thread contains starred messages - marked important by user"
            category = "Important Personal/Professional"
        elif signals.has_vip_sender:
            reasoning = "Thread contains messages from VIP sender"
            category = "Important Personal/Professional"
        elif signals.dominant_category == 'OLD_NEWSLETTER':
            reasoning = f"All {signals.message_count} messages are old newsletters"
            category = "Commercial/Marketing"
        elif signals.dominant_category == 'EXPIRED_VERIFICATION':
            reasoning = f"All {signals.message_count} messages are expired verification codes"
            category = "Time-Sensitive Expired Content"
        else:
            reasoning = f"Thread matches category: {signals.dominant_category}"
            category = signals.dominant_category

        return {
            'recommendation': signals.quick_decision,
            'category': category,
            'confidence': signals.confidence_score,
            'reasoning': reasoning,
            'key_factors': [
                f"{signals.message_count} messages",
                f"{signals.thread_age_days} days old",
                f"Category: {signals.dominant_category}"
            ],
            'detail_level': 'signals_only',
            'context_size': 0,
            'used_llm': False
        }

    def _create_error_result(self, error_msg: str) -> Dict[str, Any]:
        """Create error result (default to KEEP for safety)"""
        return {
            'recommendation': 'KEEP',
            'category': 'Analysis Error',
            'confidence': 0.3,
            'reasoning': f'Analysis failed: {error_msg}. Defaulting to KEEP for safety.',
            'key_factors': ['Analysis error', 'Safety default'],
            'detail_level': 'error',
            'context_size': 0,
            'error': error_msg
        }
