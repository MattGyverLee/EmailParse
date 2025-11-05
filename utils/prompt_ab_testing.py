"""
A/B Testing Framework for Prompts
Tests prompt variations to find optimal performance
"""

import logging
import json
import hashlib
from pathlib import Path
from typing import Dict, Any, List, Optional
from datetime import datetime
from dataclasses import dataclass, asdict
from collections import defaultdict
import random

@dataclass
class PromptVariant:
    """A prompt variant for A/B testing"""
    variant_id: str
    name: str
    prompt_content: str
    description: str
    created_at: str

@dataclass
class ABTestResult:
    """Result from A/B test analysis"""
    email_id: str
    timestamp: str
    variant_id: str

    # Analysis results
    recommendation: str
    confidence: float
    category: str

    # User feedback (if available)
    user_decision: Optional[str] = None
    user_agreed: Optional[bool] = None
    user_feedback: Optional[str] = None

class PromptABTesting:
    """A/B testing framework for prompt optimization"""

    def __init__(self, test_dir: Path = None):
        """
        Initialize A/B testing framework

        Args:
            test_dir: Directory for test data and results
        """
        self.logger = logging.getLogger(__name__)

        if test_dir is None:
            project_root = Path(__file__).parent.parent
            test_dir = project_root / 'ab_tests'

        self.test_dir = Path(test_dir)
        self.test_dir.mkdir(exist_ok=True)

        self.variants_file = self.test_dir / 'prompt_variants.json'
        self.results_file = self.test_dir / 'ab_test_results.jsonl'

        # Load existing variants
        self.variants = self._load_variants()

        self.logger.info(f"A/B testing initialized with {len(self.variants)} variants")

    def create_variant(self, name: str, prompt_content: str,
                      description: str = "") -> str:
        """
        Create a new prompt variant for testing

        Args:
            name: Variant name
            prompt_content: Prompt text
            description: Description of changes

        Returns:
            variant_id
        """
        # Generate unique ID from content hash
        content_hash = hashlib.md5(prompt_content.encode()).hexdigest()[:8]
        variant_id = f"variant_{content_hash}"

        variant = PromptVariant(
            variant_id=variant_id,
            name=name,
            prompt_content=prompt_content,
            description=description,
            created_at=datetime.now().isoformat()
        )

        self.variants[variant_id] = variant
        self._save_variants()

        self.logger.info(f"Created variant {variant_id}: {name}")

        return variant_id

    def get_variant_for_email(self, email_id: str,
                             strategy: str = "round_robin") -> PromptVariant:
        """
        Get which variant to use for an email

        Args:
            email_id: Email identifier
            strategy: Assignment strategy (round_robin, random, hash)

        Returns:
            PromptVariant to use
        """
        if not self.variants:
            raise ValueError("No variants available for testing")

        variant_list = list(self.variants.values())

        if strategy == "round_robin":
            # Use email ID to deterministically select variant
            idx = int(hashlib.md5(email_id.encode()).hexdigest(), 16) % len(variant_list)
            return variant_list[idx]

        elif strategy == "random":
            return random.choice(variant_list)

        elif strategy == "hash":
            # Hash-based consistent assignment
            hash_val = int(hashlib.md5(email_id.encode()).hexdigest(), 16)
            idx = hash_val % len(variant_list)
            return variant_list[idx]

        else:
            raise ValueError(f"Unknown strategy: {strategy}")

    def record_result(self, result: ABTestResult):
        """
        Record an A/B test result

        Args:
            result: ABTestResult to record
        """
        try:
            with open(self.results_file, 'a', encoding='utf-8') as f:
                json.dump(asdict(result), f)
                f.write('\n')

        except Exception as e:
            self.logger.error(f"Failed to record A/B test result: {e}")

    def update_user_feedback(self, email_id: str, user_decision: str,
                            user_feedback: Optional[str] = None):
        """
        Update test result with user feedback

        Args:
            email_id: Email identifier
            user_decision: User's decision (KEEP or DELETE)
            user_feedback: Optional feedback text
        """
        # Read all results, update matching one, write back
        # Note: This is not super efficient for large datasets
        # For production, use a proper database

        try:
            if not self.results_file.exists():
                return

            results = []
            updated = False

            with open(self.results_file, 'r', encoding='utf-8') as f:
                for line in f:
                    result = json.loads(line)

                    if result['email_id'] == email_id:
                        result['user_decision'] = user_decision
                        result['user_feedback'] = user_feedback

                        # Calculate agreement
                        ai_decision = result['recommendation']
                        agreed = (
                            (ai_decision == 'KEEP' and user_decision == 'KEEP') or
                            (ai_decision == 'JUNK-CANDIDATE' and user_decision == 'DELETE')
                        )
                        result['user_agreed'] = agreed
                        updated = True

                    results.append(result)

            if updated:
                # Rewrite file
                with open(self.results_file, 'w', encoding='utf-8') as f:
                    for result in results:
                        json.dump(result, f)
                        f.write('\n')

                self.logger.info(f"Updated feedback for email {email_id}")

        except Exception as e:
            self.logger.error(f"Failed to update user feedback: {e}")

    def analyze_results(self, min_samples: int = 20) -> Dict[str, Any]:
        """
        Analyze A/B test results to find best variant

        Args:
            min_samples: Minimum samples needed for statistical significance

        Returns:
            Analysis results by variant
        """
        if not self.results_file.exists():
            return {'error': 'No test results available'}

        try:
            # Load all results
            results_by_variant = defaultdict(list)

            with open(self.results_file, 'r', encoding='utf-8') as f:
                for line in f:
                    result = json.loads(line)
                    results_by_variant[result['variant_id']].append(result)

            # Analyze each variant
            analysis = {}

            for variant_id, results in results_by_variant.items():
                variant_name = self.variants[variant_id].name if variant_id in self.variants else variant_id

                total_tests = len(results)

                # User agreement metrics
                with_feedback = [r for r in results if r.get('user_agreed') is not None]
                agreement_count = sum(1 for r in with_feedback if r['user_agreed'])
                agreement_rate = agreement_count / len(with_feedback) if with_feedback else None

                # Confidence metrics
                avg_confidence = sum(r['confidence'] for r in results) / total_tests

                # Decision distribution
                decisions = [r['recommendation'] for r in results]
                keep_rate = sum(1 for d in decisions if d == 'KEEP') / total_tests

                # Statistical significance
                has_significance = len(with_feedback) >= min_samples

                analysis[variant_id] = {
                    'variant_name': variant_name,
                    'total_tests': total_tests,
                    'feedback_count': len(with_feedback),
                    'agreement_rate': round(agreement_rate, 3) if agreement_rate else None,
                    'avg_confidence': round(avg_confidence, 3),
                    'keep_rate': round(keep_rate, 3),
                    'statistically_significant': has_significance,
                    'min_samples_needed': min_samples
                }

            # Find best variant (by agreement rate)
            variants_with_feedback = {
                vid: data for vid, data in analysis.items()
                if data['agreement_rate'] is not None and data['statistically_significant']
            }

            if variants_with_feedback:
                best_variant_id = max(
                    variants_with_feedback.keys(),
                    key=lambda v: variants_with_feedback[v]['agreement_rate']
                )

                analysis['best_variant'] = {
                    'variant_id': best_variant_id,
                    'variant_name': analysis[best_variant_id]['variant_name'],
                    'agreement_rate': analysis[best_variant_id]['agreement_rate'],
                    'recommendation': 'Use this variant for production'
                }
            else:
                analysis['best_variant'] = {
                    'recommendation': 'Not enough data yet for recommendation'
                }

            return analysis

        except Exception as e:
            self.logger.error(f"Failed to analyze results: {e}", exc_info=True)
            return {'error': str(e)}

    def compare_variants(self, variant_id_a: str, variant_id_b: str) -> Dict[str, Any]:
        """
        Compare two specific variants

        Args:
            variant_id_a: First variant ID
            variant_id_b: Second variant ID

        Returns:
            Comparison results
        """
        analysis = self.analyze_results()

        if 'error' in analysis:
            return analysis

        if variant_id_a not in analysis or variant_id_b not in analysis:
            return {'error': 'One or both variants not found in results'}

        variant_a = analysis[variant_id_a]
        variant_b = analysis[variant_id_b]

        comparison = {
            'variant_a': {
                'id': variant_id_a,
                'name': variant_a['variant_name'],
                'stats': variant_a
            },
            'variant_b': {
                'id': variant_id_b,
                'name': variant_b['variant_name'],
                'stats': variant_b
            },
            'differences': {}
        }

        # Calculate differences
        if variant_a['agreement_rate'] and variant_b['agreement_rate']:
            agreement_diff = variant_a['agreement_rate'] - variant_b['agreement_rate']
            comparison['differences']['agreement_rate'] = {
                'difference': round(agreement_diff, 3),
                'percentage': round(agreement_diff * 100, 2),
                'winner': variant_id_a if agreement_diff > 0 else variant_id_b
            }

        confidence_diff = variant_a['avg_confidence'] - variant_b['avg_confidence']
        comparison['differences']['confidence'] = {
            'difference': round(confidence_diff, 3),
            'winner': variant_id_a if confidence_diff > 0 else variant_id_b
        }

        return comparison

    def print_analysis_report(self):
        """Print human-readable analysis report"""
        analysis = self.analyze_results()

        if 'error' in analysis:
            print(f"\n⚠️  {analysis['error']}")
            return

        print("\n" + "="*60)
        print("📊 PROMPT A/B TESTING RESULTS")
        print("="*60)

        best = analysis.pop('best_variant', None)

        for variant_id, stats in sorted(analysis.items()):
            print(f"\n🔬 Variant: {stats['variant_name']}")
            print(f"   ID: {variant_id}")
            print(f"   Total Tests: {stats['total_tests']}")
            print(f"   With Feedback: {stats['feedback_count']}")

            if stats['agreement_rate'] is not None:
                print(f"   Agreement Rate: {stats['agreement_rate']:.1%}")
            else:
                print(f"   Agreement Rate: No feedback yet")

            print(f"   Avg Confidence: {stats['avg_confidence']:.1%}")
            print(f"   Keep Rate: {stats['keep_rate']:.1%}")

            if stats['statistically_significant']:
                print(f"   ✅ Statistically significant")
            else:
                needed = stats['min_samples_needed'] - stats['feedback_count']
                print(f"   ⚠️  Need {needed} more samples for significance")

        if best:
            print("\n" + "="*60)
            print("🏆 BEST VARIANT")
            print("="*60)
            print(f"   {best['variant_name']} ({best['variant_id']})")
            if best.get('agreement_rate'):
                print(f"   Agreement Rate: {best['agreement_rate']:.1%}")
            print(f"   {best['recommendation']}")

        print("\n" + "="*60)

    def _load_variants(self) -> Dict[str, PromptVariant]:
        """Load variants from file"""
        if not self.variants_file.exists():
            return {}

        try:
            with open(self.variants_file, 'r', encoding='utf-8') as f:
                data = json.load(f)

            variants = {}
            for vid, vdata in data.items():
                variants[vid] = PromptVariant(**vdata)

            return variants

        except Exception as e:
            self.logger.error(f"Failed to load variants: {e}")
            return {}

    def _save_variants(self):
        """Save variants to file"""
        try:
            data = {
                vid: asdict(variant)
                for vid, variant in self.variants.items()
            }

            with open(self.variants_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2)

        except Exception as e:
            self.logger.error(f"Failed to save variants: {e}")
