from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[1]
CORE_STATIC = ROOT / 'core' / 'static' / 'core'
STATICFILES_CORE = ROOT / 'staticfiles' / 'core'
BASE_TEMPLATE = ROOT / 'core' / 'templates' / 'core' / 'base.html'

MODULE_NAMES = [
    'core-utils.js',
    'i18n-theme.js',
    'top-shortcuts.js',
    'table-list.js',
    'assistant-panel.js',
    'forms-dialogs.js',
    'shell-tabs.js',
]


def frontend_sources():
    sources = [CORE_STATIC / 'app.js']
    sources.extend(sorted((CORE_STATIC / 'js').glob('*.js')))
    return '\n'.join(path.read_text(encoding='utf-8') for path in sources)


class FrontendModuleTests(SimpleTestCase):
    def test_base_template_loads_app_as_module(self):
        text = BASE_TEMPLATE.read_text(encoding='utf-8')
        self.assertIn('type="module" src="{% static \'core/app.js\' %}"', text)

    def test_module_files_exist_in_both_static_locations(self):
        for name in MODULE_NAMES:
            with self.subTest(module=name):
                self.assertTrue((CORE_STATIC / 'js' / name).is_file())
                self.assertTrue((STATICFILES_CORE / 'js' / name).is_file())

    def test_app_entry_imports_all_modules(self):
        text = (CORE_STATIC / 'app.js').read_text(encoding='utf-8')
        for name in MODULE_NAMES:
            with self.subTest(module=name):
                self.assertIn(name, text)

    def test_global_api_hooks_are_preserved(self):
        text = frontend_sources()
        for hook in (
            'window.IPMSAssistant',
            'window.IPMS_syncTheme',
            'window.showToast',
            'window.changeListPage',
            'window.syncPageHScroll',
            'window.openFormDialog',
            'window.formDataFromDialog',
            'window.IPMS_openTab',
            'window.IPMS_closeAllTabs',
        ):
            with self.subTest(hook=hook):
                self.assertIn(hook, text)


class RefactorShimTests(SimpleTestCase):
    def test_services_shim_exports_all_public_names(self):
        from core import services

        for name in services.__all__:
            with self.subTest(name=name):
                self.assertTrue(hasattr(services, name))

    def test_assistant_context_helper_is_available(self):
        from assistant.context import assistant_shortcut_context

        self.assertTrue(callable(assistant_shortcut_context))
