(function () {
    const STORAGE_KEY = 'kku_theme';

    function getPreferredTheme() {
        try {
            const saved = localStorage.getItem(STORAGE_KEY);
            if (saved === 'light' || saved === 'dark') return saved;
        } catch (e) {}
        return 'dark';
    }

    function syncMetaThemeColor(theme) {
        const meta = document.querySelector('meta[name="theme-color"]');
        if (meta) {
            meta.setAttribute('content', theme === 'light' ? '#e6e3dc' : '#080c14');
        }
    }

    function applyTheme(theme) {
        document.documentElement.setAttribute('data-theme', theme);
        try {
            localStorage.setItem(STORAGE_KEY, theme);
        } catch (e) {}
        syncMetaThemeColor(theme);
        updateToggleButtons(theme);
    }

    function updateToggleButtons(theme) {
        const isLight = theme === 'light';
        document.querySelectorAll('.theme-toggle-btn').forEach(btn => {
            const icon = btn.querySelector('i');
            const label = btn.querySelector('.theme-label');
            if (icon) {
                icon.className = isLight ? 'bi bi-moon-stars-fill' : 'bi bi-sun-fill';
            }
            if (label) {
                label.textContent = isLight ? 'Dark' : 'Light';
            }
            btn.title = isLight ? 'สลับเป็น Dark Mode' : 'สลับเป็น Light Mode';
        });
    }

    window.toggleTheme = function () {
        const current = document.documentElement.getAttribute('data-theme') || getPreferredTheme();
        applyTheme(current === 'light' ? 'dark' : 'light');
    };

    // Apply immediately to avoid FOUC
    const initialTheme = getPreferredTheme();
    document.documentElement.setAttribute('data-theme', initialTheme);

    document.addEventListener('DOMContentLoaded', function () {
        const theme = getPreferredTheme();
        syncMetaThemeColor(theme);
        updateToggleButtons(theme);
    });
})();
