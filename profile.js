(() => {
    const brand = document.querySelector(".brand");
    const avatar = document.querySelector(".avatar");
    const presence = document.querySelector(".presence");
    const initialImage = avatar?.querySelector("img");
    function showInitial() {
        if (initialImage.parentNode === avatar) avatar.textContent = "V";
    }
    initialImage?.addEventListener("error", showInitial, { once: true });
    if (initialImage?.complete && !initialImage.naturalWidth) showInitial();

    const labels = document.documentElement.lang === "en" ? {
        online: "online",
        recent: "last seen less than 5 minutes ago",
        offline: "offline",
        unknown: "status unavailable",
    } : {
        online: "в сети",
        recent: "был в сети меньше 5 минут назад",
        offline: "не в сети",
        unknown: "статус неизвестен",
    };

    function setStatus(status) {
        if (!Object.keys(labels).includes(status)) status = "unknown";
        if (brand.dataset.status === status) return;
        brand.dataset.status = status;
        brand.title = `Telegram — ${labels[status]}`;
        brand.setAttribute("aria-label", `vvevop, ${brand.title}`);
        if (presence) {
            const label = labels[status];
            presence.textContent = status === "unknown" ? "Telegram" : label[0].toUpperCase() + label.slice(1);
        }
    }

    function setTheme(theme) {
        const colors = ["night", "deep", "frost", "mist", "lamp"];
        if (theme !== null && !colors.every(key =>
            typeof theme?.[key] === "string" && /^#[\da-f]{6}$/i.test(theme[key])
        )) return;

        const root = document.documentElement;
        root.classList.add("updating-theme");
        for (const key of colors) root.style.setProperty(`--${key}`, theme?.[key] ?? "");
        const rgb = theme?.lamp.slice(1).match(/../g).map(pair => parseInt(pair, 16));
        root.style.setProperty("--lamp-rgb", rgb?.join(", ") ?? "");
        // Применяем всю палитру за один кадр без переходов у кнопок и ссылок.
        void root.offsetWidth;
        requestAnimationFrame(() => root.classList.remove("updating-theme"));
    }

    let displayed, pending;
    async function setAvatar(hash, theme) {
        const valid = hash === null || (typeof hash === "string" && /^[\da-f]{64}$/.test(hash));
        if (!valid || hash === displayed) {
            pending = null;
            return;
        }
        if (hash === null || !avatar) {
            pending = null;
            displayed = hash;
            if (avatar) avatar.textContent = "V";
            setTheme(hash === null ? null : theme);
            return;
        }

        const src = `/api/profile/avatar/${hash}.jpg`;
        if (pending?.getAttribute("src") === src) return;
        const image = new Image();
        pending = image;
        image.alt = "V";
        image.src = src;
        try {
            await image.decode();
        } catch {
            if (pending === image) pending = null;
            return;
        }
        if (pending !== image) return;
        pending = null;
        displayed = hash;
        avatar.replaceChildren(image);
        setTheme(theme);
    }

    const staleAfter = 40000; // Два пропущенных обновления по 15 секунд с запасом.
    let stream, request, timer, expiry;
    let retryStreamAt = 0;
    let staticOnly = false;

    function update(profile) {
        setStatus(profile?.status);
        setAvatar(profile?.avatar, profile?.theme);
        clearTimeout(expiry);
        expiry = setTimeout(() => setStatus("unknown"), staleAfter);
    }

    async function poll() {
        if (stream) retryStreamAt = Date.now() + 60000;
        stream?.close();
        stream = null;
        clearTimeout(timer);
        const controller = new AbortController();
        request = controller;
        timer = setTimeout(() => controller.abort(), 10000);
        try {
            const response = await fetch("/api/profile", { cache: "no-store", signal: controller.signal });
            if (request !== controller) return;
            if (response.status === 404 && displayed === undefined) {
                // На статической копии сайта API может отсутствовать.
                staticOnly = true;
                return stop();
            }
            if (response.ok) {
                const profile = await response.json();
                if (request === controller) update(profile);
            }
        } catch {
            // При сбое оставляем последнее фото, статус сбросит таймер.
        }
        if (request !== controller) return;
        request = null;
        clearTimeout(timer);
        timer = setTimeout(connect, 15000);
    }

    function connect() {
        if (!window.EventSource || Date.now() < retryStreamAt) return poll();
        const source = new EventSource("/api/profile/events");
        stream = source;
        source.onerror = () => {
            if (stream === source) poll();
        };
        source.onmessage = event => {
            if (stream !== source) return;
            try {
                update(JSON.parse(event.data));
            } catch {
                return poll();
            }
            clearTimeout(timer);
            timer = setTimeout(poll, staleAfter);
        };
        timer = setTimeout(poll, 10000);
    }

    function stop() {
        clearTimeout(timer);
        clearTimeout(expiry);
        stream?.close();
        request?.abort();
        stream = request = timer = pending = null;
        setStatus("unknown");
    }

    function sync() {
        if (staticOnly || document.hidden || !navigator.onLine) return stop();
        if (!timer) connect();
    }

    document.addEventListener("visibilitychange", sync);
    window.addEventListener("pagehide", stop);
    window.addEventListener("pageshow", sync);
    window.addEventListener("offline", stop);
    window.addEventListener("online", sync);
    sync();
})();
