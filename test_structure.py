#!/usr/bin/env python3
"""Quick sanity script for the OpenClaw agent refactor."""
import sys


def main() -> int:
    print("=" * 60)
    print("Crossref Agent Miner - Structure Test")
    print("=" * 60)

    try:
        import crossref_agent_miner
        from crossref_agent_miner.agent_tools import TOOL_NAMES
        from crossref_agent_miner.providers import CrossrefClient
        from crossref_agent_miner.services import LiteratureService
        from crossref_agent_miner.storage import Repository

        assert crossref_agent_miner.__version__
        assert "crossref_search_works" in TOOL_NAMES
        assert CrossrefClient is not None
        assert LiteratureService is not None
        assert Repository is not None

        print("✅ Core modules imported successfully")
        print(f"✅ Tool count: {len(TOOL_NAMES)}")
        print("✅ Entrypoint: python -m crossref_agent_miner.agent_tools")
        print("=" * 60)
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"❌ Structure test failed: {exc}")
        print("=" * 60)
        return 1


if __name__ == "__main__":
    sys.exit(main())
