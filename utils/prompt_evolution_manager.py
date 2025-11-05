"""
Prompt Evolution Manager
Orchestrates prompt improvement, consolidation, and A/B testing
"""

import logging
from pathlib import Path
from typing import Dict, Any, Optional, List
from datetime import datetime

from utils.prompt_consolidator import PromptConsolidator
from utils.prompt_ab_testing import PromptABTesting, ABTestResult, PromptVariant
from utils.prompt_engine import PromptEngine

class PromptEvolutionManager:
    """Manages prompt evolution lifecycle"""

    def __init__(self, lm_client, config: Dict[str, Any] = None):
        """
        Initialize prompt evolution manager

        Args:
            lm_client: LM Studio client for LLM operations
            config: Configuration options
        """
        self.lm_client = lm_client
        self.logger = logging.getLogger(__name__)

        # Configuration
        if config is None:
            config = {}

        self.consolidation_threshold = config.get('consolidation_threshold', 10)
        self.enable_ab_testing = config.get('enable_ab_testing', False)
        self.ab_test_strategy = config.get('ab_test_strategy', 'round_robin')

        # Components
        self.consolidator = PromptConsolidator(
            lm_client=lm_client,
            consolidation_threshold=self.consolidation_threshold
        )

        self.ab_testing = PromptABTesting() if self.enable_ab_testing else None
        self.prompt_engine = PromptEngine()

        # Tracking
        self.improvement_count = 0
        self.last_consolidation = None

        self.logger.info(
            f"Prompt evolution manager initialized. "
            f"A/B testing: {self.enable_ab_testing}, "
            f"Consolidation threshold: {self.consolidation_threshold}"
        )

    def get_prompt_for_analysis(self, email_id: str = None) -> Dict[str, Any]:
        """
        Get prompt for analysis, handling A/B testing if enabled

        Args:
            email_id: Email identifier (for A/B variant assignment)

        Returns:
            Dict with 'prompt' and optionally 'variant_id'
        """
        if self.enable_ab_testing and self.ab_testing and email_id:
            # Get variant for this email
            variant = self.ab_testing.get_variant_for_email(
                email_id,
                strategy=self.ab_test_strategy
            )

            self.logger.debug(f"Using variant {variant.variant_id} for email {email_id}")

            return {
                'prompt': variant.prompt_content,
                'variant_id': variant.variant_id,
                'variant_name': variant.name
            }
        else:
            # Use current production prompt
            prompt = self.prompt_engine.get_analysis_prompt()

            return {
                'prompt': prompt,
                'variant_id': 'production',
                'variant_name': 'Production Prompt'
            }

    def record_analysis_result(self, email_id: str, analysis_result: Dict[str, Any],
                              variant_id: str = 'production'):
        """
        Record analysis result for tracking/A/B testing

        Args:
            email_id: Email identifier
            analysis_result: Result from email analysis
            variant_id: Prompt variant used
        """
        if not self.enable_ab_testing or not self.ab_testing:
            return

        try:
            result = ABTestResult(
                email_id=email_id,
                timestamp=datetime.now().isoformat(),
                variant_id=variant_id,
                recommendation=analysis_result.get('recommendation', 'UNKNOWN'),
                confidence=analysis_result.get('confidence', 0.0),
                category=analysis_result.get('category', 'Unknown')
            )

            self.ab_testing.record_result(result)

        except Exception as e:
            self.logger.error(f"Failed to record analysis result: {e}")

    def record_user_feedback(self, email_id: str, user_decision: str,
                           user_feedback: Optional[str] = None):
        """
        Record user feedback for analysis

        Args:
            email_id: Email identifier
            user_decision: User's decision (KEEP or DELETE)
            user_feedback: Optional feedback text
        """
        if self.enable_ab_testing and self.ab_testing:
            self.ab_testing.update_user_feedback(email_id, user_decision, user_feedback)

    def add_prompt_improvement(self, user_feedback: str, email_content: str,
                              original_analysis: Dict[str, Any]) -> bool:
        """
        Add improvement to prompt based on user feedback

        Args:
            user_feedback: User's explanation
            email_content: Email that was misclassified
            original_analysis: Original analysis result

        Returns:
            True if improvement added successfully
        """
        try:
            # Get improvement suggestion from LLM
            current_prompt = self.prompt_engine.get_analysis_prompt()

            suggestion = self.lm_client.suggest_prompt_update(
                current_prompt=current_prompt,
                user_feedback=user_feedback,
                email_content=email_content
            )

            if not suggestion:
                self.logger.error("Failed to get improvement suggestion")
                return False

            # Add improvement to prompt
            success = self.prompt_engine.update_prompt(
                suggested_improvement=suggestion,
                user_feedback=user_feedback,
                email_content=email_content
            )

            if success:
                self.improvement_count += 1
                self.logger.info(f"Added improvement #{self.improvement_count}")

                # Check if consolidation needed
                self._check_and_consolidate()

            return success

        except Exception as e:
            self.logger.error(f"Failed to add prompt improvement: {e}")
            return False

    def _check_and_consolidate(self):
        """Check if consolidation is needed and perform it"""
        try:
            prompt_file = self.prompt_engine.prompt_file

            needs_consolidation, count = self.consolidator.check_consolidation_needed(prompt_file)

            if needs_consolidation:
                self.logger.info(f"Consolidation triggered ({count} improvements)")

                success = self.consolidator.consolidate_prompt(prompt_file, backup=True)

                if success:
                    self.last_consolidation = datetime.now()
                    self.improvement_count = 0  # Reset counter

                    # Reload prompt engine
                    self.prompt_engine = PromptEngine()

                    self.logger.info("Prompt consolidation completed successfully")
                else:
                    self.logger.error("Prompt consolidation failed")

        except Exception as e:
            self.logger.error(f"Consolidation check failed: {e}")

    def create_ab_test_variant(self, name: str, description: str,
                              modifications: str) -> Optional[str]:
        """
        Create a new prompt variant for A/B testing

        Args:
            name: Variant name
            description: What changed
            modifications: Description of modifications to make

        Returns:
            variant_id if successful
        """
        if not self.enable_ab_testing or not self.ab_testing:
            self.logger.warning("A/B testing not enabled")
            return None

        try:
            # Start with current production prompt
            base_prompt = self.prompt_engine.get_analysis_prompt()

            # Use LLM to create variant based on modifications
            variant_prompt = self._generate_variant_prompt(base_prompt, modifications)

            if not variant_prompt:
                return None

            # Create variant
            variant_id = self.ab_testing.create_variant(
                name=name,
                prompt_content=variant_prompt,
                description=description
            )

            self.logger.info(f"Created A/B test variant: {variant_id}")

            return variant_id

        except Exception as e:
            self.logger.error(f"Failed to create A/B test variant: {e}")
            return None

    def _generate_variant_prompt(self, base_prompt: str, modifications: str) -> Optional[str]:
        """Generate variant prompt using LLM"""

        modification_request = f"""
You are a prompt engineering expert. Create a variant of this email categorization prompt.

## Base Prompt
{base_prompt[:3000]}

[... prompt continues ...]

## Requested Modifications
{modifications}

## Task
Apply the requested modifications to create a new prompt variant.
Maintain the overall structure and format, but incorporate the changes described.

Output the complete modified prompt.
"""

        try:
            import requests

            payload = {
                "model": self.lm_client.model_name,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a prompt engineering expert."
                    },
                    {
                        "role": "user",
                        "content": modification_request
                    }
                ],
                "temperature": 0.5,
                "max_tokens": 2000,
                "stream": False
            }

            response = requests.post(
                f'{self.lm_client.base_url}/v1/chat/completions',
                headers=self.lm_client.headers,
                json=payload,
                timeout=self.lm_client.timeout
            )

            response.raise_for_status()
            result = response.json()

            if 'choices' in result and len(result['choices']) > 0:
                variant = result['choices'][0]['message']['content'].strip()
                return variant

            return None

        except Exception as e:
            self.logger.error(f"Failed to generate variant prompt: {e}")
            return None

    def get_evolution_stats(self) -> Dict[str, Any]:
        """Get statistics about prompt evolution"""

        stats = {
            'improvements_since_consolidation': self.improvement_count,
            'consolidation_threshold': self.consolidation_threshold,
            'last_consolidation': self.last_consolidation.isoformat() if self.last_consolidation else None,
            'ab_testing_enabled': self.enable_ab_testing
        }

        # Add consolidation stats
        consolidation_stats = self.consolidator.get_consolidation_stats(
            self.prompt_engine.prompt_file
        )
        stats['consolidation_stats'] = consolidation_stats

        # Add A/B testing stats if enabled
        if self.enable_ab_testing and self.ab_testing:
            ab_analysis = self.ab_testing.analyze_results()
            stats['ab_testing'] = ab_analysis

        return stats

    def print_evolution_report(self):
        """Print human-readable evolution report"""

        stats = self.get_evolution_stats()

        print("\n" + "="*60)
        print("📈 PROMPT EVOLUTION STATUS")
        print("="*60)

        print(f"\n📊 Current Status:")
        print(f"   Improvements Since Last Consolidation: {stats['improvements_since_consolidation']}")
        print(f"   Consolidation Threshold: {stats['consolidation_threshold']}")

        if stats['last_consolidation']:
            print(f"   Last Consolidation: {stats['last_consolidation']}")
        else:
            print(f"   Last Consolidation: Never")

        if 'consolidation_stats' in stats and 'needs_consolidation' in stats['consolidation_stats']:
            if stats['consolidation_stats']['needs_consolidation']:
                print(f"   ⚠️  Consolidation needed!")
            else:
                print(f"   ✅ Consolidation not needed yet")

        if stats['ab_testing_enabled']:
            print(f"\n🔬 A/B Testing: Enabled")

            if 'ab_testing' in stats and 'error' not in stats['ab_testing']:
                ab_stats = stats['ab_testing']
                variant_count = len([k for k in ab_stats.keys() if k != 'best_variant'])
                print(f"   Active Variants: {variant_count}")

                if 'best_variant' in ab_stats:
                    best = ab_stats['best_variant']
                    if 'variant_name' in best:
                        print(f"   Best Performer: {best['variant_name']}")
                        if 'agreement_rate' in best:
                            print(f"   Agreement Rate: {best['agreement_rate']:.1%}")
        else:
            print(f"\n🔬 A/B Testing: Disabled")

        print("\n" + "="*60)
