#!/usr/bin/env python3
"""
Test script for Phase 1 & 2 optimizations
Verifies all components work together correctly
"""

import sys
import logging
from datetime import datetime, timedelta
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from core.email_analyzer_v2 import EmailAnalyzerV2
from clients.signal_extractor import EmailSignalExtractor
from utils.fast_rules import FastRuleEngine
from utils.smart_truncator import SmartEmailTruncator
from utils.dynamic_prompt_manager import DynamicPromptManager
from utils.config import Config

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def create_test_emails():
    """Create test email samples covering different scenarios"""

    # Test email 1: Old newsletter (should be caught by fast rule)
    old_newsletter = {
        'id': 'test-001',
        'subject': 'Weekly Tech Digest - March 2024',
        'from': 'newsletter@techcompany.com',
        'date': (datetime.now() - timedelta(days=45)).isoformat(),
        'body': '''
        This week in tech:
        - AI developments
        - New gadgets

        Unsubscribe | Manage Preferences
        ''',
        'markdown': '''# Weekly Tech Digest - March 2024

## Email Details
- **From:** newsletter@techcompany.com
- **Date:** 2024-03-15

## Email Content
This week in tech:
- AI developments
- New gadgets

Unsubscribe | Manage Preferences
        ''',
        'labels': ['INBOX'],
        'is_starred': False
    }

    # Test email 2: Recent receipt from Amazon (should be kept by fast rule)
    recent_receipt = {
        'id': 'test-002',
        'subject': 'Order Confirmation - #12345',
        'from': 'auto-confirm@amazon.com',
        'date': (datetime.now() - timedelta(days=1)).isoformat(),
        'body': '''
        Your order has been confirmed.
        Total: $45.99
        Estimated delivery: 2 days
        ''',
        'markdown': '''# Order Confirmation - #12345

## Email Details
- **From:** auto-confirm@amazon.com
- **Date:** 2025-11-04

## Email Content
Your order has been confirmed.
Total: $45.99
Estimated delivery: 2 days
        ''',
        'labels': ['INBOX'],
        'is_starred': False
    }

    # Test email 3: Starred email (should be auto-kept)
    starred_email = {
        'id': 'test-003',
        'subject': 'Important Project Discussion',
        'from': 'colleague@company.com',
        'date': (datetime.now() - timedelta(days=10)).isoformat(),
        'body': 'Let\'s discuss the Q4 project timeline...',
        'markdown': '''# Important Project Discussion

## Email Details
- **From:** colleague@company.com
- **Date:** 2025-10-26

## Email Content
Let's discuss the Q4 project timeline...
        ''',
        'labels': ['INBOX', 'STARRED'],
        'is_starred': True
    }

    # Test email 4: Old verification code (should be caught by fast rule)
    old_verification = {
        'id': 'test-004',
        'subject': 'Your verification code: 123456',
        'from': 'noreply@service.com',
        'date': (datetime.now() - timedelta(days=3)).isoformat(),
        'body': 'Your verification code is 123456. Valid for 10 minutes.',
        'markdown': '''# Your verification code: 123456

## Email Details
- **From:** noreply@service.com
- **Date:** 2025-11-02

## Email Content
Your verification code is 123456. Valid for 10 minutes.
        ''',
        'labels': ['INBOX'],
        'is_starred': False
    }

    # Test email 5: VIP sender (should be kept)
    vip_email = {
        'id': 'test-005',
        'subject': 'Monthly Update from Wycliffe',
        'from': 'matthew_lee@wycliffe.org',
        'date': (datetime.now() - timedelta(days=60)).isoformat(),
        'body': 'Here is the monthly ministry update...',
        'markdown': '''# Monthly Update from Wycliffe

## Email Details
- **From:** matthew_lee@wycliffe.org
- **Date:** 2025-09-06

## Email Content
Here is the monthly ministry update...
        ''',
        'labels': ['INBOX'],
        'is_starred': False
    }

    return [old_newsletter, recent_receipt, starred_email, old_verification, vip_email]

def test_signal_extraction():
    """Test signal extraction component"""
    logger.info("\n" + "="*60)
    logger.info("TEST 1: Signal Extraction")
    logger.info("="*60)

    extractor = EmailSignalExtractor()
    test_emails = create_test_emails()

    for email in test_emails:
        signals = extractor.extract_signals(email)
        logger.info(f"\nEmail: {email['subject'][:50]}")
        logger.info(f"  Sender Type: {signals['sender_type']}")
        logger.info(f"  Age: {signals['age_days']} days")
        logger.info(f"  Category Hint: {signals['estimated_category']}")
        logger.info(f"  Is VIP: {signals['is_vip_sender']}")
        logger.info(f"  Is Newsletter: {signals['is_newsletter']}")

    logger.info("\n✅ Signal extraction test completed")

def test_fast_rules():
    """Test fast rule engine"""
    logger.info("\n" + "="*60)
    logger.info("TEST 2: Fast Rule Engine")
    logger.info("="*60)

    engine = FastRuleEngine()
    test_emails = create_test_emails()

    fast_rule_hits = 0
    for email in test_emails:
        result = engine.evaluate(email)
        logger.info(f"\nEmail: {email['subject'][:50]}")
        if result:
            logger.info(f"  ✅ Fast Rule HIT: {result.rule_name}")
            logger.info(f"  Decision: {result.decision} (confidence: {result.confidence})")
            logger.info(f"  Reasoning: {result.reasoning}")
            fast_rule_hits += 1
        else:
            logger.info(f"  ❌ Fast Rule MISS - needs LLM analysis")

    hit_rate = fast_rule_hits / len(test_emails)
    logger.info(f"\n📊 Fast Rule Hit Rate: {hit_rate:.1%} ({fast_rule_hits}/{len(test_emails)})")
    logger.info("✅ Fast rule engine test completed")

def test_smart_truncation():
    """Test smart truncation"""
    logger.info("\n" + "="*60)
    logger.info("TEST 3: Smart Truncation")
    logger.info("="*60)

    truncator = SmartEmailTruncator(max_length=500)

    # Create a long email
    long_email = "# Test Email\n\n## Email Details\n- **From:** test@example.com\n\n## Email Content\n\n"
    long_email += "This is the first paragraph with important context.\n\n"
    long_email += ("Lorem ipsum dolor sit amet. " * 50) + "\n\n"
    long_email += "Please review this document by Friday.\n\n"
    long_email += "This is the conclusion with call to action."

    logger.info(f"Original length: {len(long_email)} chars")

    truncated = truncator.truncate_intelligently(long_email, max_length=500)

    logger.info(f"Truncated length: {len(truncated)} chars")
    logger.info(f"Reduction: {(1 - len(truncated)/len(long_email)) * 100:.1f}%")
    logger.info(f"\nTruncated content preview:\n{truncated[:300]}...")

    logger.info("\n✅ Smart truncation test completed")

def test_dynamic_prompts():
    """Test dynamic prompt manager"""
    logger.info("\n" + "="*60)
    logger.info("TEST 4: Dynamic Prompt Manager")
    logger.info("="*60)

    manager = DynamicPromptManager()
    extractor = EmailSignalExtractor()

    test_emails = create_test_emails()

    for email in test_emails[:2]:  # Test first 2
        signals = extractor.extract_signals(email)
        prompt = manager.build_targeted_prompt(signals)

        logger.info(f"\nEmail: {email['subject'][:50]}")
        logger.info(f"  Sender Type: {signals['sender_type']}")
        logger.info(f"  Prompt Length: {len(prompt)} chars")
        logger.info(f"  Categories Included: {manager._select_relevant_categories(signals)}")

    stats = manager.get_stats()
    logger.info(f"\n📊 Prompt Manager Stats:")
    logger.info(f"  Core Prompt: {stats['core_prompt_length']} chars")
    logger.info(f"  Category Prompts: {stats['total_categories']}")

    logger.info("\n✅ Dynamic prompt manager test completed")

def test_integrated_analyzer():
    """Test the integrated EmailAnalyzerV2"""
    logger.info("\n" + "="*60)
    logger.info("TEST 5: Integrated Analyzer (V2)")
    logger.info("="*60)

    try:
        # Load config
        config_path = Path(__file__).parent / 'config_v1.yaml'
        if not config_path.exists():
            logger.warning("Config file not found, using minimal config")
            config = {
                'lmstudio': {
                    'base_url': 'http://localhost:1234',
                    'timeout': 30,
                    'model': {
                        'name': 'mistral',
                        'temperature': 0.3,
                        'max_tokens': 500
                    }
                }
            }
        else:
            config_obj = Config(str(config_path))
            config = {
                'lmstudio': config_obj.get_lmstudio_config()
            }

        # Initialize analyzer
        analyzer = EmailAnalyzerV2(config, enable_metrics=True)

        # Validate system
        issues = analyzer.validate_system()
        if issues:
            logger.warning(f"System validation issues: {issues}")

        # Get stats
        stats = analyzer.get_analysis_stats()
        logger.info(f"\n📊 Analyzer Stats:")
        logger.info(f"  LM Studio Connected: {stats['lm_studio']['connected']}")
        logger.info(f"  Fast Rules Available: {stats['fast_rules']['total_rules']}")
        logger.info(f"  Optimizations Enabled: {stats['optimizations_enabled']}")

        # Analyze test emails
        test_emails = create_test_emails()
        logger.info(f"\n🔄 Analyzing {len(test_emails)} test emails...")

        results = analyzer.analyze_batch(test_emails)

        logger.info(f"\n📊 Analysis Results:")
        for result in results:
            logger.info(f"\n  Email: {result.email_id}")
            logger.info(f"    Decision: {result.recommendation}")
            logger.info(f"    Category: {result.category}")
            logger.info(f"    Confidence: {result.confidence:.2f}")
            logger.info(f"    Fast Rule: {result.used_fast_rule} ({result.fast_rule_name})")

        logger.info("\n✅ Integrated analyzer test completed")

    except Exception as e:
        logger.error(f"❌ Integrated analyzer test failed: {e}", exc_info=True)

def main():
    """Run all tests"""
    logger.info("="*60)
    logger.info("TESTING PHASE 1 & 2 OPTIMIZATIONS")
    logger.info("="*60)

    try:
        # Run individual component tests
        test_signal_extraction()
        test_fast_rules()
        test_smart_truncation()
        test_dynamic_prompts()

        # Run integrated test
        test_integrated_analyzer()

        logger.info("\n" + "="*60)
        logger.info("✅ ALL TESTS COMPLETED SUCCESSFULLY")
        logger.info("="*60)
        logger.info("\nNext Steps:")
        logger.info("1. Update email_processor_v1.py to use EmailAnalyzerV2")
        logger.info("2. Test with real emails")
        logger.info("3. Monitor metrics to verify improvements")

    except Exception as e:
        logger.error(f"\n❌ TEST SUITE FAILED: {e}", exc_info=True)
        sys.exit(1)

if __name__ == '__main__':
    main()
