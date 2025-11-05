"""
Enhanced Email Analysis Pipeline (V2)
Integrates fast rules, signal extraction, smart truncation, and dynamic prompts
"""

import json
import logging
import time
from typing import Dict, Any, Optional, List
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from clients.lmstudio_client import LMStudioClient
from clients.signal_extractor import EmailSignalExtractor
from utils.prompt_engine import PromptEngine
from utils.dynamic_prompt_manager import DynamicPromptManager
from utils.fast_rules import FastRuleEngine, FastRuleResult
from utils.smart_truncator import SmartEmailTruncator
from utils.metrics import MetricsTracker, AnalysisMetrics
from core.progressive_thread_analyzer import ProgressiveThreadAnalyzer
from utils.prompt_evolution_manager import PromptEvolutionManager

@dataclass
class EmailAnalysisResult:
    """Result of email analysis"""
    email_id: str
    recommendation: str  # KEEP or JUNK-CANDIDATE
    category: str
    confidence: float
    reasoning: str
    key_factors: List[str]
    red_flags: List[str] = None
    analysis_timestamp: str = None
    model_used: str = None
    used_fast_rule: bool = False
    fast_rule_name: Optional[str] = None
    signals: Optional[Dict[str, Any]] = None

    def __post_init__(self):
        if self.analysis_timestamp is None:
            self.analysis_timestamp = datetime.now().isoformat()
        if self.red_flags is None:
            self.red_flags = []

class EmailAnalyzerV2:
    """Enhanced email analysis pipeline with optimizations"""

    def __init__(self, config: Dict[str, Any], enable_metrics: bool = True,
                 enable_prompt_evolution: bool = False):
        """
        Initialize enhanced email analyzer

        Args:
            config: Configuration dictionary
            enable_metrics: Whether to track performance metrics
            enable_prompt_evolution: Whether to enable prompt evolution features
        """
        self.config = config
        self.logger = logging.getLogger(__name__)

        # Initialize all components
        self.signal_extractor = EmailSignalExtractor()
        self.fast_rule_engine = FastRuleEngine()
        self.smart_truncator = SmartEmailTruncator(max_length=4000)
        self.lm_client = LMStudioClient(config)
        self.prompt_manager = DynamicPromptManager()

        # Thread analysis
        self.thread_analyzer = ProgressiveThreadAnalyzer(
            lm_client=self.lm_client,
            enable_progressive=True
        )

        # Prompt evolution
        self.enable_prompt_evolution = enable_prompt_evolution
        if enable_prompt_evolution:
            self.prompt_evolution = PromptEvolutionManager(
                lm_client=self.lm_client,
                config=config.get('prompt_evolution', {})
            )
        else:
            self.prompt_evolution = None

        # Legacy prompt engine for fallback/updates
        self.prompt_engine = PromptEngine()

        # Metrics tracking
        self.enable_metrics = enable_metrics
        if enable_metrics:
            self.metrics_tracker = MetricsTracker()
        else:
            self.metrics_tracker = None

        # Test LM Studio connection
        if not self.lm_client.test_connection():
            self.logger.warning("LM Studio connection failed - LLM analysis will not work")

        self.logger.info(
            f"EmailAnalyzerV2 initialized with all optimizations enabled. "
            f"Prompt evolution: {enable_prompt_evolution}"
        )

    def analyze_email(self, email_data: Dict[str, Any]) -> Optional[EmailAnalysisResult]:
        """
        Analyze a single email using optimized pipeline

        Pipeline:
        1. Extract signals
        2. Try fast rules (70% hit rate expected)
        3. If needed, use LLM with smart truncation + dynamic prompt

        Args:
            email_data: Email data with 'id', 'markdown', and other metadata

        Returns:
            EmailAnalysisResult or None if analysis failed
        """
        start_time = time.time()
        email_id = email_data.get('id', 'unknown')

        try:
            # Step 1: Extract signals
            signal_start = time.time()
            signals = self.signal_extractor.extract_signals(email_data)
            signal_time = time.time() - signal_start

            self.logger.debug(f"Extracted signals for {email_id}: {signals['estimated_category']}")

            # Step 2: Try fast rules first
            fast_rule_result = self.fast_rule_engine.evaluate(email_data)

            if fast_rule_result:
                # Fast rule made a decision - no LLM needed!
                self.logger.info(f"Email {email_id} decided by fast rule: {fast_rule_result.rule_name}")

                result = EmailAnalysisResult(
                    email_id=email_id,
                    recommendation=fast_rule_result.decision,
                    category=fast_rule_result.category,
                    confidence=fast_rule_result.confidence,
                    reasoning=fast_rule_result.reasoning,
                    key_factors=fast_rule_result.key_factors,
                    used_fast_rule=True,
                    fast_rule_name=fast_rule_result.rule_name,
                    signals=signals
                )

                total_time = time.time() - start_time

                # Record metrics
                if self.metrics_tracker:
                    self._record_metrics(
                        email_id=email_id,
                        result=result,
                        signal_time=signal_time,
                        llm_time=0,
                        total_time=total_time,
                        original_length=len(email_data.get('markdown', '')),
                        truncated_length=0,
                        prompt_length=0
                    )

                return result

            # Step 3: Fast rule didn't match - use LLM with optimizations
            self.logger.info(f"Email {email_id} needs LLM analysis")

            llm_start = time.time()
            result = self._analyze_with_llm(email_data, signals)
            llm_time = time.time() - llm_start

            if result:
                result.signals = signals
                total_time = time.time() - start_time

                # Record metrics
                if self.metrics_tracker:
                    email_markdown = email_data.get('markdown', '')
                    truncated = self.smart_truncator.truncate_intelligently(email_markdown)
                    prompt = self.prompt_manager.build_targeted_prompt(signals)

                    self._record_metrics(
                        email_id=email_id,
                        result=result,
                        signal_time=signal_time,
                        llm_time=llm_time,
                        total_time=total_time,
                        original_length=len(email_markdown),
                        truncated_length=len(truncated),
                        prompt_length=len(prompt)
                    )

                return result
            else:
                self.logger.error(f"LLM analysis failed for email {email_id}")
                return None

        except Exception as e:
            self.logger.error(f"Failed to analyze email {email_id}: {e}", exc_info=True)
            return None

    def _analyze_with_llm(self, email_data: Dict[str, Any], signals: Dict[str, Any]) -> Optional[EmailAnalysisResult]:
        """
        Analyze email using LLM with smart truncation and dynamic prompt

        Args:
            email_data: Email data
            signals: Extracted signals

        Returns:
            EmailAnalysisResult or None
        """
        try:
            email_id = email_data.get('id', 'unknown')
            email_markdown = email_data.get('markdown', '')

            if not email_markdown:
                self.logger.error(f"No markdown content for email {email_id}")
                return None

            # Smart truncation
            truncated_email = self.smart_truncator.truncate_intelligently(email_markdown)

            # Build dynamic prompt based on signals
            targeted_prompt = self.prompt_manager.build_targeted_prompt(signals)

            self.logger.info(
                f"Analyzing {email_id} with LLM - "
                f"Email: {len(email_markdown)}→{len(truncated_email)} chars, "
                f"Prompt: {len(targeted_prompt)} chars"
            )

            # Analyze with LM Studio
            raw_result = self.lm_client.analyze_email(truncated_email, targeted_prompt)

            if not raw_result:
                self.logger.error(f"LM Studio analysis failed for email {email_id}")
                return None

            # Convert to structured result
            result = EmailAnalysisResult(
                email_id=email_id,
                recommendation=raw_result.get('recommendation', 'KEEP'),
                category=raw_result.get('category', 'Unknown'),
                confidence=float(raw_result.get('confidence', 0.5)),
                reasoning=raw_result.get('reasoning', 'No reasoning provided'),
                key_factors=raw_result.get('key_factors', []),
                red_flags=raw_result.get('red_flags', []),
                model_used=self.lm_client.model_name,
                used_fast_rule=False
            )

            # Validate recommendation
            if result.recommendation not in ['KEEP', 'JUNK-CANDIDATE']:
                self.logger.warning(f"Invalid recommendation '{result.recommendation}' for email {email_id}, defaulting to KEEP")
                result.recommendation = 'KEEP'

            # Validate confidence
            if not 0.0 <= result.confidence <= 1.0:
                self.logger.warning(f"Invalid confidence {result.confidence} for email {email_id}, defaulting to 0.5")
                result.confidence = 0.5

            self.logger.info(f"Email {email_id} analyzed: {result.recommendation} (confidence: {result.confidence:.2f})")
            return result

        except Exception as e:
            self.logger.error(f"Failed LLM analysis: {e}", exc_info=True)
            return None

    def _record_metrics(self, email_id: str, result: EmailAnalysisResult,
                       signal_time: float, llm_time: float, total_time: float,
                       original_length: int, truncated_length: int, prompt_length: int):
        """Record metrics for this analysis"""
        if not self.metrics_tracker:
            return

        metrics = AnalysisMetrics(
            email_id=email_id,
            timestamp=datetime.now().isoformat(),
            used_fast_rule=result.used_fast_rule,
            fast_rule_name=result.fast_rule_name,
            used_llm=not result.used_fast_rule,
            signal_extraction_time=signal_time,
            llm_time=llm_time,
            total_time=total_time,
            original_email_length=original_length,
            truncated_email_length=truncated_length if truncated_length > 0 else original_length,
            prompt_length=prompt_length,
            total_context_sent=truncated_length + prompt_length if truncated_length > 0 else 0,
            recommendation=result.recommendation,
            confidence=result.confidence,
            category=result.category
        )

        self.metrics_tracker.record_analysis(metrics)

    def update_user_feedback(self, email_id: str, user_decision: str):
        """
        Update metrics with user feedback

        Args:
            email_id: Email ID
            user_decision: User's decision (KEEP or DELETE)
        """
        if self.metrics_tracker:
            self.metrics_tracker.update_user_feedback(email_id, user_decision)

    def analyze_batch(self, emails: List[Dict[str, Any]]) -> List[EmailAnalysisResult]:
        """
        Analyze a batch of emails

        Args:
            emails: List of email data dictionaries

        Returns:
            List of EmailAnalysisResult objects
        """
        results = []

        for i, email in enumerate(emails, 1):
            self.logger.info(f"Analyzing email {i}/{len(emails)}")

            result = self.analyze_email(email)
            if result:
                results.append(result)
            else:
                self.logger.warning(f"Skipping email {email.get('id', 'unknown')} due to analysis failure")

        self.logger.info(f"Completed analysis of {len(results)}/{len(emails)} emails")

        # Print session summary if metrics enabled
        if self.metrics_tracker:
            self.metrics_tracker.print_session_summary()
            self.metrics_tracker.print_comparison_summary()

        return results

    def analyze_thread(self, thread_messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Analyze an email thread using progressive analysis

        Args:
            thread_messages: List of messages in the thread

        Returns:
            Thread analysis result
        """
        try:
            self.logger.info(f"Analyzing thread with {len(thread_messages)} messages")

            # Use progressive thread analyzer
            result = self.thread_analyzer.analyze_thread(thread_messages)

            self.logger.info(
                f"Thread analysis complete: {result.get('recommendation', 'UNKNOWN')}, "
                f"detail level: {result.get('detail_level', 'unknown')}"
            )

            return result

        except Exception as e:
            self.logger.error(f"Failed to analyze thread: {e}", exc_info=True)
            return {
                'recommendation': 'KEEP',
                'category': 'Analysis Error',
                'confidence': 0.3,
                'reasoning': f'Thread analysis failed: {e}',
                'key_factors': ['Analysis error'],
                'error': str(e)
            }

    def update_prompt_from_feedback(self, email_data: Dict[str, Any], user_feedback: str,
                                  original_analysis: EmailAnalysisResult) -> bool:
        """
        Update the prompt based on user feedback

        Args:
            email_data: The email that was misclassified
            user_feedback: User's explanation for their decision
            original_analysis: Original LLM analysis result

        Returns:
            True if prompt was updated successfully
        """
        try:
            self.logger.info("Requesting prompt improvement from LLM")

            # Get current prompt (use legacy for now)
            current_prompt = self.prompt_engine.get_analysis_prompt()
            email_markdown = email_data.get('markdown', '')

            # Ask LLM for improvement suggestion
            suggestion = self.lm_client.suggest_prompt_update(
                current_prompt=current_prompt,
                user_feedback=user_feedback,
                email_content=email_markdown
            )

            if suggestion:
                self.logger.info("Received prompt improvement suggestion from LLM")

                # Update the prompt using legacy engine
                success = self.prompt_engine.update_prompt(
                    suggested_improvement=suggestion,
                    user_feedback=user_feedback,
                    email_content=email_markdown
                )

                if success:
                    self.logger.info("Prompt updated successfully")
                    # TODO: In future, integrate this with dynamic prompt manager
                    return True
                else:
                    self.logger.error("Failed to update prompt")
                    return False
            else:
                self.logger.warning("No improvement suggestion received from LLM")
                return False

        except Exception as e:
            self.logger.error(f"Failed to update prompt from feedback: {e}")
            return False

    def get_analysis_stats(self) -> Dict[str, Any]:
        """Get statistics about the analysis system"""
        try:
            # Test LM Studio connection
            lm_connected = self.lm_client.test_connection()

            # Get component stats
            fast_rule_stats = self.fast_rule_engine.get_stats()

            stats = {
                "lm_studio": {
                    "connected": lm_connected,
                    "base_url": self.lm_client.base_url,
                    "model_name": self.lm_client.model_name,
                    "temperature": self.lm_client.temperature,
                    "max_tokens": self.lm_client.max_tokens
                },
                "fast_rules": fast_rule_stats,
                "prompt_manager": self.prompt_manager.get_stats(),
                "system_status": "ready" if lm_connected else "lm_studio_disconnected",
                "optimizations_enabled": {
                    "signal_extraction": True,
                    "fast_rules": True,
                    "smart_truncation": True,
                    "dynamic_prompts": True,
                    "metrics_tracking": self.enable_metrics
                }
            }

            # Add session metrics if available
            if self.metrics_tracker:
                stats["session_metrics"] = self.metrics_tracker.get_session_stats()

            return stats

        except Exception as e:
            self.logger.error(f"Failed to get analysis stats: {e}")
            return {"error": str(e)}

    def validate_system(self) -> List[str]:
        """
        Validate that all system components are working

        Returns:
            List of validation issues (empty if all good)
        """
        issues = []

        try:
            # Check LM Studio connection
            if not self.lm_client.test_connection():
                issues.append("LM Studio is not accessible - check if server is running")

            # Check prompt files
            core_prompt_file = self.prompt_manager.prompts_dir / 'core_prompt.md'
            if not core_prompt_file.exists():
                issues.append(f"Core prompt file not found: {core_prompt_file}")

            # Check category prompts
            for category in ['marketing', 'transaction', 'automated', 'personal']:
                cat_file = self.prompt_manager.categories_dir / f'{category}.md'
                if not cat_file.exists():
                    issues.append(f"Category prompt file not found: {cat_file}")

            self.logger.info(f"System validation complete: {len(issues)} issues found")

        except Exception as e:
            issues.append(f"System validation error: {e}")

        return issues

    def print_performance_summary(self):
        """Print performance summary to console"""
        if self.metrics_tracker:
            self.metrics_tracker.print_session_summary()
            self.metrics_tracker.print_comparison_summary()
        else:
            self.logger.warning("Metrics tracking not enabled")
