(() => {
    const preference = "vvevop.language";
    const lang = document.documentElement.lang;
    const navigation = performance.getEntriesByType("navigation")[0];

    // Учитываем выбор при новом визите. Переходы по сайту и история уже содержат язык.
    if (lang === "ru" && navigation?.type === "navigate" &&
        !document.referrer.startsWith(location.origin + "/")) {
        try {
            if (localStorage.getItem(preference) === "en") {
                const english = document.querySelector('link[hreflang="en"]');
                return location.replace(english.href + location.search + location.hash);
            }
        } catch {
            // Ссылки на обе версии работают и при заблокированном хранилище.
        }
    }

    document.addEventListener("DOMContentLoaded", () => {
        const links = document.querySelectorAll(".languages a");
        function syncLinks() {
            for (const link of links) {
                link.search = location.search;
                link.hash = location.hash;
            }
        }
        syncLinks();
        window.addEventListener("hashchange", syncLinks);

        for (const link of links) {
            link.addEventListener("click", event => {
                if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
                if (link.hreflang === lang) event.preventDefault();
                try {
                    localStorage.setItem(preference, link.hreflang);
                } catch {
                    // При запрете записи язык сохраняется в адресе страницы.
                }
            });
        }
    });
})();
