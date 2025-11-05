"""
Analysis Metrics Tracking
Tracks performance improvements from optimization changes
"""

import logging
import json
from pathlib import Path
from typing import Dict, Any, List, Optional
from datetime import datetime
from dataclasses import dataclass, asdict
from collections import defaultdict

@dataclass
class AnalysisMetrics:
    """Metrics for a single email analysis"""
    email_id: str
    timestamp: str

    # Decision path
    used_fast_rule: bool
    fast_rule_name: Optional[str]
    used_llm: bool

    # Performance
    signal_extraction_time: float  # seconds
    llm_time: float  # seconds
    total_time: float  # seconds

    # Context size
    original_email_length: int
    truncated_email_length: int
    prompt_length: int
    total_context_sent: int  # prompt + email

    # Results
    recommendation: str  # KEEP or JUNK-CANDIDATE
    confidence: float
    category: str

    # User feedback (if available)
    user_decision: Optional[str] = None
    user_agreed: Optional[bool] = None

class MetricsTracker:
    """Tracks and aggregates analysis metrics"""

    def __init__(self, metrics_file: Path = None):
        """
        Initialize metrics tracker

        Args:
            metrics_file: Path to metrics log file (JSONL format)
        """
        self.logger = logging.getLogger(__name__)

        if metrics_file is None:
            project_root = Path(__file__).parent.parent
            metrics_file = project_root / 'metrics_log.jsonl'

        self.metrics_file = Path(metrics_file)

        # In-memory metrics for current session
        self.session_metrics: List[AnalysisMetrics] = []
        self.session_start = datetime.now()

        self.logger.info(f"Metrics tracker initialized, logging to {self.metrics_file}")

    def record_analysis(self, metrics: AnalysisMetrics):
        """
        Record metrics for an email analysis

        Args:
            metrics: AnalysisMetrics object
        """
        # Add to session
        self.session_metrics.append(metrics)

        # Append to file
        try:
            with open(self.metrics_file, 'a', encoding='utf-8') as f:
                json.dump(asdict(metrics), f)
                f.write('\n')
        except Exception as e:
            self.logger.error(f"Failed to write metrics to file: {e}")

    def update_user_feedback(self, email_id: str, user_decision: str):
        """
        Update metrics with user feedback

        Args:
            email_id: Email identifier
            user_decision: User's decision (KEEP or DELETE)
        """
        # Update in session metrics
        for metrics in self.session_metrics:
            if metrics.email_id == email_id:
                metrics.user_decision = user_decision
                metrics.user_agreed = (
                    (metrics.recommendation == 'KEEP' and user_decision == 'KEEP') or
                    (metrics.recommendation == 'JUNK-CANDIDATE' and user_decision == 'DELETE')
                )
                break

    def get_session_stats(self) -> Dict[str, Any]:
        """Get statistics for current session"""
        if not self.session_metrics:
            return {
                'total_emails': 0,
                'session_duration': 0,
            }

        total = len(self.session_metrics)
        fast_rule_count = sum(1 for m in self.session_metrics if m.used_fast_rule)
        llm_count = sum(1 for m in self.session_metrics if m.used_llm)

        # Calculate averages
        avg_signal_time = sum(m.signal_extraction_time for m in self.session_metrics) / total
        avg_llm_time = sum(m.llm_time for m in self.session_metrics if m.used_llm) / llm_count if llm_count > 0 else 0
        avg_total_time = sum(m.total_time for m in self.session_metrics) / total

        avg_original_length = sum(m.original_email_length for m in self.session_metrics) / total
        avg_truncated_length = sum(m.truncated_email_length for m in self.session_metrics if m.used_llm) / llm_count if llm_count > 0 else 0
        avg_prompt_length = sum(m.prompt_length for m in self.session_metrics if m.used_llm) / llm_count if llm_count > 0 else 0
        avg_context_sent = sum(m.total_context_sent for m in self.session_metrics if m.used_llm) / llm_count if llm_count > 0 else 0

        # User agreement
        with_feedback = [m for m in self.session_metrics if m.user_agreed is not None]
        agreement_rate = sum(1 for m in with_feedback if m.user_agreed) / len(with_feedback) if with_feedback else None

        # Fast rule breakdown
        fast_rule_breakdown = defaultdict(int)
        for m in self.session_metrics:
            if m.fast_rule_name:
                fast_rule_breakdown[m.fast_rule_name] += 1

        session_duration = (datetime.now() - self.session_start).total_seconds()

        return {
            'total_emails': total,
            'session_duration': round(session_duration, 2),
            'emails_per_minute': round((total / session_duration) * 60, 2) if session_duration > 0 else 0,

            'fast_rule_hit_rate': round(fast_rule_count / total, 3) if total > 0 else 0,
            'llm_usage_rate': round(llm_count / total, 3) if total > 0 else 0,
            'fast_rule_breakdown': dict(fast_rule_breakdown),

            'avg_times': {
                'signal_extraction': round(avg_signal_time, 3),
                'llm_analysis': round(avg_llm_time, 3),
                'total_per_email': round(avg_total_time, 3),
            },

            'avg_context_sizes': {
                'original_email': int(avg_original_length),
                'truncated_email': int(avg_truncated_length),
                'prompt': int(avg_prompt_length),
                'total_sent_to_llm': int(avg_context_sent),
            },

            'context_reduction': {
                'email_reduction_percent': round((1 - avg_truncated_length / avg_original_length) * 100, 2) if avg_original_length > 0 else 0,
            },

            'user_agreement_rate': round(agreement_rate, 3) if agreement_rate is not None else None,
            'feedback_count': len(with_feedback),
        }

    def get_comparison_vs_baseline(self, baseline: Dict[str, Any] = None) -> Dict[str, Any]:
        """
        Compare current performance vs baseline

        Args:
            baseline: Baseline metrics to compare against

        Returns:
            Comparison statistics
        """
        if baseline is None:
            # Default baseline (estimated from original system)
            baseline = {
                'fast_rule_hit_rate': 0.0,  # No fast rules before
                'avg_context_sent': 4000,  # Was sending full emails
                'avg_prompt_length': 5000,  # Long monolithic prompt (218 lines ~5000 chars)
                'llm_usage_rate': 1.0,  # 100% of emails went to LLM
            }

        current = self.get_session_stats()

        if current['total_emails'] == 0:
            return {'error': 'No metrics to compare'}

        comparison = {
            'baseline': baseline,
            'current': current,
            'improvements': {}
        }

        # Calculate improvements
        if 'fast_rule_hit_rate' in baseline:
            improvement = current['fast_rule_hit_rate'] - baseline['fast_rule_hit_rate']
            comparison['improvements']['fast_rule_hit_rate'] = {
                'baseline': baseline['fast_rule_hit_rate'],
                'current': current['fast_rule_hit_rate'],
                'improvement': round(improvement, 3),
                'improvement_percent': round(improvement * 100, 2),
            }

        if 'avg_context_sent' in baseline:
            baseline_context = baseline['avg_context_sent']
            current_context = current['avg_context_sizes']['total_sent_to_llm']
            reduction = baseline_context - current_context
            comparison['improvements']['context_size'] = {
                'baseline': baseline_context,
                'current': current_context,
                'reduction': reduction,
                'reduction_percent': round((reduction / baseline_context) * 100, 2) if baseline_context > 0 else 0,
            }

        if 'llm_usage_rate' in baseline:
            reduction = baseline['llm_usage_rate'] - current['llm_usage_rate']
            comparison['improvements']['llm_calls_avoided'] = {
                'baseline_rate': baseline['llm_usage_rate'],
                'current_rate': current['llm_usage_rate'],
                'reduction': round(reduction, 3),
                'emails_saved': int(current['total_emails'] * reduction),
            }

        return comparison

    def print_session_summary(self):
        """Print human-readable session summary"""
        stats = self.get_session_stats()

        print("\n" + "="*60)
        print("📊 EMAIL ANALYSIS SESSION SUMMARY")
        print("="*60)

        print(f"\n🔢 Volume:")
        print(f"  Total Emails Analyzed: {stats['total_emails']}")
        print(f"  Session Duration: {stats['session_duration']:.0f}s")
        print(f"  Processing Rate: {stats['emails_per_minute']:.1f} emails/minute")

        print(f"\n⚡ Decision Path:")
        print(f"  Fast Rule Hit Rate: {stats['fast_rule_hit_rate']:.1%}")
        print(f"  LLM Usage Rate: {stats['llm_usage_rate']:.1%}")

        if stats['fast_rule_breakdown']:
            print(f"\n  Fast Rule Breakdown:")
            for rule, count in sorted(stats['fast_rule_breakdown'].items(), key=lambda x: x[1], reverse=True):
                print(f"    - {rule}: {count}")

        print(f"\n⏱️  Average Times:")
        print(f"  Signal Extraction: {stats['avg_times']['signal_extraction']*1000:.0f}ms")
        print(f"  LLM Analysis: {stats['avg_times']['llm_analysis']:.2f}s")
        print(f"  Total per Email: {stats['avg_times']['total_per_email']:.2f}s")

        print(f"\n📏 Context Sizes:")
        print(f"  Original Email: {stats['avg_context_sizes']['original_email']:,} chars")
        print(f"  Truncated Email: {stats['avg_context_sizes']['truncated_email']:,} chars")
        print(f"  Prompt: {stats['avg_context_sizes']['prompt']:,} chars")
        print(f"  Total Sent to LLM: {stats['avg_context_sizes']['total_sent_to_llm']:,} chars")
        print(f"  Email Reduction: {stats['context_reduction']['email_reduction_percent']:.1f}%")

        if stats['user_agreement_rate'] is not None:
            print(f"\n✅ User Agreement:")
            print(f"  Agreement Rate: {stats['user_agreement_rate']:.1%}")
            print(f"  Feedback Count: {stats['feedback_count']}/{stats['total_emails']}")

        print("\n" + "="*60)

    def print_comparison_summary(self, baseline: Dict[str, Any] = None):
        """Print comparison vs baseline"""
        comparison = self.get_comparison_vs_baseline(baseline)

        if 'error' in comparison:
            print(f"\n⚠️  {comparison['error']}")
            return

        print("\n" + "="*60)
        print("📈 PERFORMANCE IMPROVEMENT vs BASELINE")
        print("="*60)

        improvements = comparison['improvements']

        if 'fast_rule_hit_rate' in improvements:
            data = improvements['fast_rule_hit_rate']
            print(f"\n⚡ Fast Rule Performance:")
            print(f"  Baseline: {data['baseline']:.1%}")
            print(f"  Current:  {data['current']:.1%}")
            print(f"  Improvement: +{data['improvement_percent']:.1f}%")

        if 'llm_calls_avoided' in improvements:
            data = improvements['llm_calls_avoided']
            print(f"\n🚀 LLM Efficiency:")
            print(f"  Baseline LLM Usage: {data['baseline_rate']:.1%}")
            print(f"  Current LLM Usage:  {data['current_rate']:.1%}")
            print(f"  LLM Calls Avoided: {data['emails_saved']} emails ({data['reduction']:.1%})")

        if 'context_size' in improvements:
            data = improvements['context_size']
            print(f"\n💾 Context Size Reduction:")
            print(f"  Baseline: {data['baseline']:,} chars")
            print(f"  Current:  {data['current']:,} chars")
            print(f"  Reduction: {data['reduction']:,} chars ({data['reduction_percent']:.1f}%)")

        print("\n" + "="*60)
