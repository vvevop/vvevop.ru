(() => {
    const preference = "vvevop.language";
    const lang = document.documentElement.lang;
    const navigation = performance.getEntriesByType("navigation")[0];
    const internal = document.referrer.startsWith(location.origin + "/");

    // Учитываем выбор при новом визите. Переходы по сайту и история уже содержат язык.
    if (lang === "ru" && navigation?.type === "navigate" && !internal) {
        try {
            if (localStorage.getItem(preference) === "en") {
                const english = document.querySelector('link[hreflang="en"]');
                return location.replace(english.href + location.search + location.hash);
            }
        } catch {
            // Ссылки на обе версии работают и при заблокированном хранилище.
        }
    }

    // У каждой страницы свой хедер. Передаём следующей только положение
    // индикаторов, в том числе если переход прервали повторным кликом.
    const headerKey = "vvevop.header";
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    const easing = "cubic-bezier(0.2, 0, 0, 1)";
    const languageEnd = lang === "en" ? 1 : 0;
    let languagePosition = () => languageEnd;

    function moveLine(active, from) {
        const to = active.getBoundingClientRect();
        const dx = from.left - to.left;
        const dy = from.top - to.top - scrollY;
        if (!to.width || Math.abs(dx) + Math.abs(dy) + Math.abs(from.width - to.width) < 0.5) return;

        const line = document.createElement("span");
        line.className = "nav-line";
        active.append(line);
        const start = `translate(${dx}px, ${dy}px) scaleX(${from.width / to.width})`;
        const slide = line.animate({ transform: [start, "none"] }, { duration: 400, easing });
        slide.onfinish = () => line.remove();
    }

    function moveLanguage(from) {
        if (Math.abs(from - languageEnd) < 0.001) return;
        const group = document.querySelector(".languages");
        const [first, last] = group.querySelectorAll("a");
        const highlight = document.createElement("span");
        highlight.className = "language-highlight";
        highlight.setAttribute("aria-hidden", "true");
        highlight.dataset.first = first.textContent;
        highlight.dataset.last = last.textContent;
        group.append(highlight);

        // Маска перемещается поверх неподвижных букв, сохраняя контраст.
        const mask = x => `inset(0 ${(1 - x) * 50}% 0 ${x * 50}% round 999px)`;
        const slide = highlight.animate({ clipPath: [mask(from), mask(languageEnd)] },
            { duration: 300, easing, fill: "both" });
        languagePosition = () => from + (languageEnd - from) * slide.effect.getComputedTiming().progress;
        slide.onfinish = () => {
            languagePosition = () => languageEnd;
            highlight.remove();
        };
    }

    function showHeader(restored = false) {
        let previous;
        try {
            previous = JSON.parse(sessionStorage.getItem(headerKey));
            sessionStorage.removeItem(headerKey);
        } catch {
            return;
        }
        if (!previous || previous.path === location.pathname ||
            (!restored && navigation?.type !== "back_forward" && !internal)) return;

        function start() {
            if (reduced.matches || previous.viewport !== innerWidth || Date.now() - previous.time > 5000) return;
            moveLine(document.querySelector("nav a[aria-current]"), previous);
            moveLanguage(previous.languagePosition);
            if (previous.lang !== lang) document.documentElement.classList.add("translating");
        }

        if (restored) return start();
        // Измеряем уже оформленные ссылки до первого кадра, не ждём картинок.
        requestAnimationFrame(function prepare() {
            if (!document.querySelector("main")) {
                if (document.readyState === "loading") requestAnimationFrame(prepare);
                return;
            }
            const pending = [...document.querySelectorAll('link[rel="stylesheet"]')].find(link => !link.sheet);
            if (pending) pending.addEventListener("load", prepare, { once: true });
            else start();
        });
    }

    function resetHeader() {
        for (const indicator of document.querySelectorAll(".nav-line, .language-highlight")) {
            for (const animation of indicator.getAnimations()) animation.cancel();
            indicator.remove();
        }
        document.documentElement.classList.remove("translating");
        languagePosition = () => languageEnd;
    }

    if (Element.prototype.animate && CSS.supports("selector(:has(*))")) {
        showHeader();
        reduced.addEventListener("change", resetHeader);
        window.addEventListener("pageshow", event => {
            if (event.persisted) showHeader(true);
        });
        window.addEventListener("pagehide", () => {
            const active = document.querySelector("nav a[aria-current]");
            if (!active || reduced.matches) return;
            const line = active.querySelector(".nav-line");
            const { left, width } = (line || active).getBoundingClientRect();
            const top = active.getBoundingClientRect().top + scrollY;
            try {
                sessionStorage.setItem(headerKey, JSON.stringify({
                    path: location.pathname, time: Date.now(), viewport: innerWidth,
                    left, top, width, lang, languagePosition: languagePosition(),
                }));
            } catch {
                // Навигация работает и без доступа к sessionStorage.
            }
            resetHeader();
        });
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
