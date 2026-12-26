(() => {
    const preference = "vvevop.language";
    const root = document.documentElement;
    const header = document.querySelector("header");
    const nav = header.querySelector("nav");
    const languages = header.querySelector(".languages");
    const alternates = document.querySelectorAll('link[rel="alternate"]');
    const description = document.querySelector('meta[name="description"]');
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    const easing = "cubic-bezier(0.2, 0, 0, 1)";

    // У каждой версии раздела свой main и footer. Переносим готовые узлы,
    // шапка, фон и подключение к Telegram остаются на месте.
    const pages = new Map();
    for (const template of document.querySelectorAll("template[data-path]")) {
        const { path, lang, title, description } = template.dataset;
        const content = template.content;
        pages.set(path, {
            lang, title, description,
            header: content.querySelector("header"),
            main: content.querySelector("main"),
            footer: content.querySelector("footer"),
        });
        template.remove();
    }
    let current = {
        lang: root.lang, title: document.title, description: description.content,
        header: header.cloneNode(true),
        main: document.querySelector("main"),
        footer: document.querySelector("footer"),
    };
    pages.set(location.pathname, current);
    let languagePosition = () => current.lang === "en" ? 1 : 0;
    // При навигации с клавиатуры фокус остаётся на ссылке в шапке.
    const announcement = document.createElement("span");
    announcement.className = "page-announcement";
    announcement.setAttribute("role", "status");
    document.body.append(announcement);

    function syncLinks() {
        for (const link of languages.querySelectorAll("a")) {
            link.search = location.search;
            link.hash = location.hash;
        }
    }

    function moveLine(from) {
        const active = nav.querySelector("[aria-current]");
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
        const end = current.lang === "en" ? 1 : 0;
        if (Math.abs(from - end) < 0.001) return;
        const [first, last] = languages.querySelectorAll("a");
        const highlight = document.createElement("span");
        highlight.className = "language-highlight";
        highlight.setAttribute("aria-hidden", "true");
        highlight.dataset.first = first.textContent;
        highlight.dataset.last = last.textContent;
        languages.append(highlight);

        // Маска перемещается поверх неподвижных букв, сохраняя контраст.
        const mask = x => `inset(0 ${(1 - x) * 50}% 0 ${x * 50}% round 999px)`;
        const slide = highlight.animate({ clipPath: [mask(from), mask(end)] },
            { duration: 300, easing, fill: "both" });
        languagePosition = () => from + (end - from) * slide.effect.getComputedTiming().progress;
        slide.onfinish = () => {
            languagePosition = () => end;
            highlight.remove();
        };
    }

    function resetHeader() {
        for (const indicator of header.querySelectorAll(".nav-line, .language-highlight")) {
            for (const animation of indicator.getAnimations()) animation.cancel();
            indicator.remove();
        }
        root.classList.remove("translating");
        languagePosition = () => current.lang === "en" ? 1 : 0;
    }

    function render(next, animate = true) {
        if (next === current) return syncLinks();
        const translated = current.lang !== next.lang;
        const motion = animate && !reduced.matches && Element.prototype.animate && CSS.supports("selector(:has(*))");
        let line, position;
        if (motion) {
            const active = nav.querySelector("[aria-current]");
            const rect = (active.querySelector(".nav-line") || active).getBoundingClientRect();
            line = { left: rect.left, width: rect.width, top: active.getBoundingClientRect().top + scrollY };
            position = languagePosition();
        }
        resetHeader();
        root.lang = next.lang;
        document.title = next.title;
        description.content = next.description;
        for (const alternate of alternates) {
            const link = next.header.querySelector(`[hreflang="${alternate.hreflang}"]`);
            alternate.href = link.getAttribute("href");
        }
        const source = next.header.querySelectorAll("a");
        header.querySelectorAll("a").forEach((link, index) => {
            const target = source[index];
            link.setAttribute("href", target.getAttribute("href"));
            if (target.hasAttribute("aria-current")) link.setAttribute("aria-current", target.getAttribute("aria-current"));
            else link.removeAttribute("aria-current");
            if (link.textContent !== target.textContent) link.textContent = target.textContent;
        });
        for (const group of [nav, languages]) {
            const target = next.header.querySelector(group === nav ? "nav" : ".languages");
            group.setAttribute("aria-label", target.getAttribute("aria-label"));
        }
        current.main.replaceWith(next.main);
        current.footer.replaceWith(next.footer);
        current = next;
        syncLinks();
        if (animate) announcement.textContent = current.title;
        document.dispatchEvent(new Event("vvevop:navigate"));
        if (motion) {
            moveLine(line);
            moveLanguage(position);
            if (translated) root.classList.add("translating");
        }
    }

    function navigate(event) {
        if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey ||
            event.shiftKey || event.altKey) return;
        const link = event.target.closest("a[href]");
        if (!link || link.origin !== location.origin || link.target || link.hasAttribute("download")) return;
        if (languages.contains(link)) {
            try {
                localStorage.setItem(preference, link.hreflang);
            } catch {
                // При запрете записи язык сохраняется в адресе страницы.
            }
        }
        const next = pages.get(link.pathname);
        if (!next || link.hash && !languages.contains(link)) return;
        event.preventDefault();
        if (link.href === location.href) {
            if (!languages.contains(link)) window.scrollTo(0, 0);
            return;
        }
        const fromHeader = header.contains(link);
        try {
            history.pushState(null, "", link.href);
        } catch {
            return location.assign(link.href);
        }
        render(next);
        const anchor = location.hash && document.getElementById(location.hash.slice(1));
        if (anchor) anchor.scrollIntoView();
        else window.scrollTo(0, 0);
        if (!fromHeader) {
            current.main.tabIndex = -1;
            current.main.focus({ preventScroll: true });
        }
    }

    syncLinks();
    document.addEventListener("click", navigate);
    window.addEventListener("hashchange", syncLinks);
    window.addEventListener("popstate", () => {
        const next = pages.get(location.pathname);
        if (next) render(next);
        else location.reload();
    });
    reduced.addEventListener("change", resetHeader);
    window.addEventListener("pagehide", resetHeader);

    // При прямом визите применяем сохранённый язык до первого кадра.
    // Адрес из истории и переход по ссылке внутри сайта уже содержат язык.
    const navigation = performance.getEntriesByType("navigation")[0];
    if (root.lang === "ru" && navigation?.type === "navigate" &&
        !document.referrer.startsWith(location.origin + "/")) {
        let preferred;
        try { preferred = localStorage.getItem(preference); } catch { return; }
        if (preferred !== "en") return;
        const english = languages.querySelector('[hreflang="en"]');
        const next = pages.get(english.pathname);
        if (!next) return location.replace(english.href);
        history.replaceState(null, "", english.href);
        render(next, false);
    }
})();
