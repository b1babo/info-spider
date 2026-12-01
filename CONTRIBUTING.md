# Contributing to Info-Spider

Thank you for your interest in contributing to Info-Spider! This document provides guidelines and instructions for contributing.

## 🤝 How to Contribute

### Reporting Bugs

Before creating bug reports, please check existing issues to avoid duplicates. When creating a bug report, include:

- **Clear title and description** of the problem
- **Steps to reproduce** the issue
- **Expected behavior** vs. **actual behavior**
- **Environment details** (OS, Python version, browser type)
- **Logs/screenshots** if applicable

### Suggesting Enhancements

Enhancement suggestions are welcome! Please provide:

- **Clear description** of the suggested feature
- **Use cases** for the feature
- **Potential implementation** ideas (if you have any)

### Adding New Actors

We welcome contributions for new platforms! To add a new actor:

1. **Create the actor file** in `src/actors/<your_platform>/your_actor.py` — it is discovered automatically
2. **Inherit from `BaseActor`** (set `actor_name` / `actor_description` / `mode`) and implement `init` / `cleanup`
3. **Register business actions** using `self.register_action()` — `create` / `status` / `close` are **not** actions (run creates, GET session is status, close endpoint closes)
4. **Save results** via `await session.save_resources(resources)` (upsert + dedup + growth snapshot)
5. **Update documentation** in `README.md`

Example structure:
```python
from typing import Any, Dict
from src.actors.base import BaseActor
from src.models import Resource

class YourPlatformActor(BaseActor):
    actor_name = "your_platform_actor"
    actor_description = "Description here"
    mode = "browser"  # or "api"

    def setup_actions(self):
        self.register_action("extract_data", self.action_extract_data,
                             description="Extract data",
                             params_schema={"params": [...]})

    async def init(self, session, params):
        url = params.get("url") or session.url
        await session.page.goto(url)
        return {"status": "success", "url": session.page.url}

    async def cleanup(self, session):
        self.stop_flag = True  # flags only; SessionManager closes pages/connections
        return {"status": "success"}

    async def action_extract_data(self, session, params) -> Dict[str, Any]:
        resources = []  # build Resource(...) objects
        stats = await session.save_resources(resources)
        return {"status": "success", "storage_stats": stats}
```

See `CLAUDE.md` for the full development guide and the dependency direction rule (`server → sessions → actors → browser/profiles → storage`).

## 🛠️ Development Setup

```bash
# Clone the repository
git clone https://github.com/yourusername/info-spider.git
cd info-spider

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows

# Install in development mode
pip install -e .

# Install development dependencies
pip install pytest black mypy flake8

# Install Playwright browsers
playwright install
```

## 📝 Code Style

- **PEP 8** compliant code
- **Black** for formatting (`black .`)
- **Type hints** where appropriate
- **Docstrings** for public methods and classes

## 🧪 Testing

The test suite was removed together with the legacy task-model architecture and has
not been rebuilt yet. When adding tests, target the new `src/` interfaces (actors,
sessions, storage, server routes) rather than the deleted `core/` modules.

Manual smoke test against a running server:

```bash
python main.py --server start
python main.py --actors
python main.py --run <actor> --profile <profile> --url <url>
python main.py --session <sid> --action <action> --action-params '{}'
python main.py --session <sid> --close
python main.py --server stop
```

## 📤 Pull Request Process

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Make your changes
4. Add/update tests
5. Ensure all tests pass
6. Commit with clear messages
7. Push to your fork
8. Create a Pull Request

### Pull Request Checklist

- [ ] Code follows project style guidelines
- [ ] Tests added/updated and passing
- [ ] Documentation updated
- [ ] Commit messages are clear and descriptive
- [ ] No merge conflicts

## 📜 License

By contributing, you agree that your contributions will be licensed under the **MIT License**.

## 💬 Communication

- **GitHub Issues** - Bug reports and feature requests
- **GitHub Discussions** - General questions and ideas

Thank you for contributing! 🎉
