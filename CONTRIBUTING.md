# Contributing to DJI Drone Metadata Embedder

Thank you for your interest in contributing! This project has matured into a production-ready tool with comprehensive documentation and automated processes. We welcome contributions from the DJI drone community.

Working with an AI coding agent (Claude Code, Copilot, Cursor, …)? Point it at [`AGENTS.md`](AGENTS.md) first — it carries the conventions, test gates, and invariants every change must follow.

## 🎯 **Project Status: Production Ready**

All major milestones (M1-M4) have been completed. The project now features professional documentation, comprehensive testing, and automated release processes. Future contributions should focus on maintenance, new model support, and community enhancements.

## 🧭 **Project direction**

Drone telemetry is dual-use; this project deliberately leans toward the open, accountability side of that — **transparency, verification, provenance, georeferencing, and GIS/FMV interoperability** in service of journalism, human-rights and conflict documentation, search-and-rescue, and humanitarian/environmental work. Please keep contributions in that spirit; we don't build targeting or other offensive capabilities. See [Intended use & scope](README.md#intended-use--scope).

## 🤝 **Ways to Contribute**

### 1. Report Issues & Bugs
- **Use the GitHub issue tracker** to report bugs or unexpected behavior
- **Include diagnostic information**: Run `dji-embed doctor` and include the output
- **Provide drone details**: DJI model, firmware version, and DJI Fly app version  
- **Include a sample**: One or two SRT blocks with the coordinates blanked, see [Sharing a sample safely](#sharing-a-sample-safely)
- **Expected vs actual behavior**: Clear description of what should happen vs what does happen

### 2. Add Support for New DJI Models
The project supports major DJI models (Mini 3/4 Pro, Air 3, Avata 2, Mavic 3 Enterprise), but new models are released regularly:

1. **Create an issue** with title "New Model Support: [Model Name]"
2. **Provide a sample**: Paste one or two SRT blocks with the coordinates blanked, see [Sharing a sample safely](#sharing-a-sample-safely)
3. **Include format details**: Video filename patterns and any unique characteristics
4. **Test with existing tool**: Try processing with current version and note any issues

### Sharing a sample safely

**Please don't attach a whole `.SRT` file.** Issues are public, and the file holds
the exact path of the flight and often the place you took off from, which may be
your home. `--redact` doesn't help here: it cleans the files `dji-embed` creates,
not the `.SRT` itself.

One or two blocks are enough:

1. Open the `.SRT` in a text editor and copy a block from the middle of the
   flight: the number, the time line and all the text below it.
2. Replace every digit after the decimal point in the coordinates with 0, in
   `GPS(...)`, `HOME(...)` and anywhere else they appear. For example,
   `GPS(39.906217,116.391305,69.800)` becomes `GPS(39.000000,116.000000,69.800)`.
3. Leave the rest as it is, because the layout matters too.

### 3. Submit Code Changes
1. **Fork the repository** and create a feature branch
2. **Follow conventional commits**: Use `feat:`, `fix:`, `docs:` prefixes (see [CHANGELOG_AUTOMATION.md](docs/CHANGELOG_AUTOMATION.md))
3. **Test thoroughly**: Use the sample fixtures in `/samples` directory for testing
4. **Update documentation**: Add your changes to troubleshooting guide or decision table if relevant
5. **Submit a pull request** with clear description of changes

## 🛠️ **Development Setup**

### Quick Start
1. **Clone the repository**:
   ```bash
   git clone https://github.com/CallMarcus/dji-drone-metadata-embedder.git
   cd dji-drone-metadata-embedder
   ```

2. **Install [uv](https://docs.astral.sh/uv/)** (one-time):
   ```bash
   # macOS/Linux
   curl -LsSf https://astral.sh/uv/install.sh | sh
   # Windows
   powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

3. **Set up development environment**:
   ```bash
   uv sync --extra dev
   ```
   This creates a managed `.venv` and installs the project plus all dev
   tools (pytest, ruff, mypy, etc.) from the pinned `uv.lock`.

4. **Verify setup**:
   ```bash
   # Run tests
   uv run pytest -q

   # Test CLI
   uv run dji-embed --help
   uv run dji-embed doctor

   # Test with a sample fixture
   uv run dji-embed convert csv samples/air3/clip.SRT -o ../clip.csv
   ```

   Tip: `uv run <cmd>` transparently activates the managed venv. If you
   prefer an activated shell, run `source .venv/bin/activate` after the
   first `uv sync`.

## 📝 **Code Style & Standards**

### Coding Guidelines
- **Follow PEP 8**: Use `ruff` for linting (automatically enforced in CI)
- **Conventional commits**: Use `feat:`, `fix:`, `docs:`, `ci:` prefixes for automatic changelog generation
- **Type hints**: Include type annotations for new functions
- **Meaningful names**: Use descriptive variable and function names
- **Document regex**: Add comments for complex regex patterns

### Testing Requirements
- **All changes must be tested**: Add tests for new functionality
- **Use sample fixtures**: Test with provided samples in `/samples` directory
- **Cross-platform**: Tests must pass on Windows and Linux (Python 3.11, 3.12 and 3.14)
- **CLI smoke tests**: Include basic CLI tests for new commands or options

### Example: Adding New DJI Format Support

Positions are read by shared functions in `src/dji_metadata_embedder/utilities.py`,
so that `embed`, the maps, `convert` and `validate` agree. Extend those instead of
adding a regex to one command. The steps are in
[AGENTS.md](AGENTS.md#adding-support-for-a-new-dji-model), and
[SRT_FORMATS.md](docs/SRT_FORMATS.md#adding-support-for-new-formats) has a code example.

## 🧪 **Testing Your Changes**

### Before Submitting
1. **Test with sample fixtures**: Use `/samples` directory for initial testing
2. **Test with real footage**: Verify with multiple SRT/MP4 files from your specific drone model
3. **Validate output**: Check that GPS metadata is correctly embedded and JSON output is accurate
4. **Cross-format compatibility**: Ensure existing formats still work correctly
5. **Run full test suite**: Execute `uv run pytest` to ensure no regressions

### Testing Commands
```bash
# Convert a sample and look at the result
uv run dji-embed convert csv samples/mini4pro/clip.SRT -o ../clip.csv
uv run dji-embed convert gpx samples/avata2/clip.SRT -o ../clip.gpx

# Draw a sample flight on a map
uv run dji-embed flightmap samples/air3 -o ../map.html

# Check that the CLI works as expected
uv run dji-embed doctor
uv run dji-embed --help
```

The sample folders hold telemetry, not playable videos. To try `embed`,
`validate` or `check`, use a folder with your own MP4 and SRT files, outside the
repository.

## 📚 **Documentation Updates**

When adding new features or model support:

1. **Update core documentation**:
   - Add to [decision table](docs/decision-table.md) if it affects user workflows
   - Include in [troubleshooting guide](docs/troubleshooting.md) if there are common issues
   - Add to [SRT_FORMATS.md](docs/SRT_FORMATS.md) for new format specifications

2. **Update the reference docs**: new CLI options go in the [command reference](docs/cli-reference.md), new models in [SRT_FORMATS.md](docs/SRT_FORMATS.md). The README is a short landing page — touch it only when a change belongs in its "Which command do I need?" table, its feature summary, or its model list

3. **Changelog**: Conventional commits automatically generate changelog entries

Releases are maintainer-run; see [RELEASE.md](docs/RELEASE.md).

## 🔄 **Pull Request Guidelines**

### PR Requirements
- **Conventional commit title**: Use `feat:`, `fix:`, `docs:` prefixes
- **Reference issues**: Link to related GitHub issues  
- **Clear description**: Explain what changes and why
- **Test evidence**: Include sample output showing the feature works
- **Documentation**: Update relevant docs for user-facing changes

### PR Template Checklist
- [ ] Tests added/updated for new functionality
- [ ] Documentation updated (if applicable)  
- [ ] Sample fixtures tested
- [ ] Cross-platform compatibility verified
- [ ] No breaking changes to existing functionality
- [ ] Conventional commit format used

## 🆘 **Getting Help**

### Community Support
- **GitHub Issues**: Best place for technical questions and bug reports
- **Discussions**: General questions about usage and workflows
- **Sample fixtures**: Use provided `/samples` for testing and examples

### What to Include When Asking for Help
- Output of `dji-embed doctor`
- Your operating system and Python version
- DJI drone model and firmware version
- One or two SRT blocks with the coordinates blanked, see [Sharing a sample safely](#sharing-a-sample-safely)
- Complete error messages and expected behavior

## 📄 **License**

By contributing, you agree that your contributions will be licensed under the MIT License.

---

*Thank you for helping make DJI Metadata Embedder better for the entire drone community!* 🚁
