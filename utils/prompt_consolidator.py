"""
Prompt Consolidation System
Merges accumulated prompt improvements to prevent bloat
"""

import logging
import re
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime
import json

class PromptConsolidator:
    """Consolidates prompt improvements periodically to prevent bloat"""

    def __init__(self, lm_client, consolidation_threshold: int = 10):
        """
        Initialize prompt consolidator

        Args:
            lm_client: LM Studio client for LLM-assisted consolidation
            consolidation_threshold: Number of improvements before triggering consolidation
        """
        self.lm_client = lm_client
        self.consolidation_threshold = consolidation_threshold
        self.logger = logging.getLogger(__name__)

    def check_consolidation_needed(self, prompt_file: Path) -> Tuple[bool, int]:
        """
        Check if prompt needs consolidation

        Args:
            prompt_file: Path to prompt file

        Returns:
            (needs_consolidation, improvement_count)
        """
        try:
            content = prompt_file.read_text(encoding='utf-8')

            # Count improvements in the log
            improvement_count = content.count('### Version')

            needs_consolidation = improvement_count >= self.consolidation_threshold

            self.logger.info(
                f"Prompt has {improvement_count} improvements. "
                f"Consolidation {'needed' if needs_consolidation else 'not needed'} "
                f"(threshold: {self.consolidation_threshold})"
            )

            return needs_consolidation, improvement_count

        except Exception as e:
            self.logger.error(f"Failed to check consolidation: {e}")
            return False, 0

    def consolidate_prompt(self, prompt_file: Path, backup: bool = True) -> bool:
        """
        Consolidate prompt improvements into cohesive rules

        Args:
            prompt_file: Path to prompt file to consolidate
            backup: Whether to backup before consolidation

        Returns:
            True if consolidation succeeded
        """
        try:
            self.logger.info(f"Starting prompt consolidation for {prompt_file}")

            # Read current prompt
            content = prompt_file.read_text(encoding='utf-8')

            # Split into base prompt and improvement log
            base_prompt, improvement_log = self._split_prompt_and_log(content)

            if not improvement_log:
                self.logger.info("No improvement log found, nothing to consolidate")
                return False

            # Backup if requested
            if backup:
                self._backup_prompt(prompt_file, reason="pre-consolidation")

            # Use LLM to consolidate improvements
            consolidated_rules = self._llm_consolidate(base_prompt, improvement_log)

            if not consolidated_rules:
                self.logger.error("LLM consolidation failed")
                return False

            # Merge consolidated rules into base prompt
            new_prompt = self._merge_consolidated_rules(base_prompt, consolidated_rules)

            # Add consolidation metadata
            new_prompt = self._add_consolidation_metadata(new_prompt, improvement_log)

            # Write new prompt
            prompt_file.write_text(new_prompt, encoding='utf-8')

            self.logger.info(f"Prompt consolidation completed. New size: {len(new_prompt)} chars")

            # Archive the improvement log
            self._archive_improvement_log(prompt_file, improvement_log)

            return True

        except Exception as e:
            self.logger.error(f"Failed to consolidate prompt: {e}", exc_info=True)
            return False

    def _split_prompt_and_log(self, content: str) -> Tuple[str, str]:
        """Split prompt into base content and improvement log"""

        # Find the improvement log section
        log_marker = "## Prompt Improvement Log"

        if log_marker in content:
            parts = content.split(log_marker, 1)
            base_prompt = parts[0].strip()
            improvement_log = log_marker + "\n" + parts[1].strip()
            return base_prompt, improvement_log
        else:
            return content.strip(), ""

    def _llm_consolidate(self, base_prompt: str, improvement_log: str) -> Optional[str]:
        """Use LLM to consolidate improvements into cohesive rules"""

        consolidation_request = f"""
You are a prompt engineering expert. Your task is to consolidate a series of prompt improvements into cohesive, non-redundant rules.

## Current Base Prompt
{base_prompt[:2000]}

[... base prompt continues ...]

## Improvement Log to Consolidate
{improvement_log}

## Task
Review all the improvements in the log and:
1. Identify common themes and patterns
2. Merge overlapping or redundant rules
3. Eliminate contradictions
4. Create consolidated, actionable guidelines
5. Organize by category (KEEP criteria, JUNK criteria, age rules, etc.)

## Output Format
Provide the consolidated rules in markdown format, organized by category.
Focus on actionable, clear guidelines that incorporate the learnings from all improvements.

Do NOT include the entire original prompt - only provide the NEW consolidated rules section.
"""

        try:
            self.logger.info("Requesting LLM consolidation...")

            # Call LLM
            from clients.lmstudio_client import LMStudioClient

            payload = {
                "model": self.lm_client.model_name,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a prompt engineering expert specializing in consolidating improvements."
                    },
                    {
                        "role": "user",
                        "content": consolidation_request
                    }
                ],
                "temperature": 0.5,
                "max_tokens": 1500,
                "stream": False
            }

            import requests
            response = requests.post(
                f'{self.lm_client.base_url}/v1/chat/completions',
                headers=self.lm_client.headers,
                json=payload,
                timeout=self.lm_client.timeout
            )

            response.raise_for_status()
            result = response.json()

            if 'choices' in result and len(result['choices']) > 0:
                consolidated = result['choices'][0]['message']['content'].strip()
                self.logger.info(f"LLM consolidation received: {len(consolidated)} chars")
                return consolidated
            else:
                self.logger.error("Unexpected LLM response format")
                return None

        except Exception as e:
            self.logger.error(f"LLM consolidation request failed: {e}")
            return None

    def _merge_consolidated_rules(self, base_prompt: str, consolidated_rules: str) -> str:
        """Merge consolidated rules into base prompt"""

        # Add a new section for consolidated learnings
        merged = base_prompt + "\n\n"
        merged += "---\n\n"
        merged += "## Consolidated Learnings\n\n"
        merged += "The following rules have been learned and consolidated from user feedback:\n\n"
        merged += consolidated_rules
        merged += "\n\n---\n"

        return merged

    def _add_consolidation_metadata(self, prompt: str, original_log: str) -> str:
        """Add metadata about the consolidation"""

        improvement_count = original_log.count('### Version')

        metadata = f"""

## Consolidation History

### Consolidation performed on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
- Consolidated {improvement_count} prompt improvements
- Previous improvement log archived
- Consolidated rules integrated into prompt

"""

        return prompt + metadata

    def _backup_prompt(self, prompt_file: Path, reason: str):
        """Backup prompt file before modification"""

        backup_dir = prompt_file.parent / 'prompt_history'
        backup_dir.mkdir(exist_ok=True)

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_file = backup_dir / f"{prompt_file.stem}_{timestamp}_{reason}.md"

        content = prompt_file.read_text(encoding='utf-8')
        backup_file.write_text(content, encoding='utf-8')

        self.logger.info(f"Backed up prompt to {backup_file}")

    def _archive_improvement_log(self, prompt_file: Path, improvement_log: str):
        """Archive the consolidated improvement log"""

        archive_dir = prompt_file.parent / 'prompt_history'
        archive_dir.mkdir(exist_ok=True)

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        archive_file = archive_dir / f"improvement_log_{timestamp}.md"

        archive_content = f"""# Archived Improvement Log
Consolidated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

{improvement_log}
"""

        archive_file.write_text(archive_content, encoding='utf-8')

        self.logger.info(f"Archived improvement log to {archive_file}")

    def get_consolidation_stats(self, prompt_file: Path) -> Dict[str, Any]:
        """Get statistics about prompt consolidation status"""

        try:
            content = prompt_file.read_text(encoding='utf-8')

            # Count various metrics
            improvement_count = content.count('### Version')
            consolidation_count = content.count('## Consolidation History')
            total_length = len(content)
            line_count = len(content.split('\n'))

            # Find last consolidation date
            last_consolidation = None
            if '### Consolidation performed on' in content:
                match = re.search(r'### Consolidation performed on ([\d-]+ [\d:]+)', content)
                if match:
                    last_consolidation = match.group(1)

            return {
                'total_length': total_length,
                'line_count': line_count,
                'improvement_count': improvement_count,
                'consolidation_count': consolidation_count,
                'last_consolidation': last_consolidation,
                'needs_consolidation': improvement_count >= self.consolidation_threshold,
                'threshold': self.consolidation_threshold
            }

        except Exception as e:
            self.logger.error(f"Failed to get consolidation stats: {e}")
            return {'error': str(e)}
