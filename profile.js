(() => {
    const brand = document.querySelector(".brand");
    let avatar, presence;
    const english = {
        online: "online",
        recent: "last seen less than 5 minutes ago",
        offline: "offline",
        unknown: "status unavailable",
    };
    const russian = {
        online: "в сети",
        recent: "был в сети меньше 5 минут назад",
        offline: "не в сети",
        unknown: "статус неизвестен",
    };

    function setStatus(status, force = false) {
        const labels = document.documentElement.lang === "en" ? english : russian;
        if (!Object.keys(labels).includes(status)) status = "unknown";
        if (!force && brand.dataset.status === status) return;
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

    // Сразу запрашиваем фото параллельно с потоком. ETag у /img/avatar.jpg
    // совпадает с версией из события, поэтому второй запрос обычно не нужен.
    const digest = /^[\da-f]{64}$/;
    let latest, photo, loading, themeVersion;

    function discardPhoto() {
        if (!photo) return;
        URL.revokeObjectURL(photo.src);
        photo.remove();
        photo = null;
    }

    async function loadPhoto(hash) {
        const controller = new AbortController();
        loading = { hash, controller };
        const timeout = setTimeout(() => controller.abort(), 10000);
        let src;
        try {
            const url = hash ? `/api/profile/avatar/${hash}.jpg` : "/img/avatar.jpg";
            const response = await fetch(url, { signal: controller.signal, priority: "high" });
            if (!response.ok) return;
            const version = hash || response.headers.get("ETag")?.replace(/^W\/|"/g, "");
            const image = new Image();
            if (digest.test(version)) image.dataset.avatar = version;
            src = URL.createObjectURL(await response.blob());
            image.src = src;
            await image.decode();
            if (loading?.controller !== controller) return;
            loading = null;
            if (!latest || latest.avatar === image.dataset.avatar) {
                discardPhoto();
                photo = image;
                src = null;
            }
            syncPhoto();
        } catch {
            // Сохраняем показанное фото до следующего события или восстановления сети.
        } finally {
            clearTimeout(timeout);
            if (src) URL.revokeObjectURL(src);
            if (loading?.controller === controller) loading = null;
        }
    }

    function syncPhoto() {
        const hash = latest?.avatar;
        if (hash === null || (loading?.hash && loading.hash !== hash)) {
            loading?.controller.abort();
            loading = null;
        }
        if (hash === null || (!avatar && hash && photo?.dataset.avatar !== hash)) discardPhoto();
        if (avatar) {
            if (photo && photo.parentNode !== avatar) {
                photo.alt = avatar.hasAttribute("aria-hidden") ? "" : "V";
                avatar.replaceChildren(photo);
            } else if (!photo) {
                avatar.textContent = "V";
            }
            if (hash !== null && (!photo || photo.dataset.avatar !== hash && hash)) {
                if (!loading) loadPhoto(hash);
                return;
            }
        }
        if (latest && themeVersion !== hash) {
            themeVersion = hash;
            setTheme(hash === null ? null : latest.theme);
        }
    }

    function bindPage() {
        avatar = document.querySelector(".avatar");
        presence = document.querySelector(".presence");
        setStatus(brand.dataset.status, true);
        syncPhoto();
    }

    const staleAfter = 40000; // Два пропущенных обновления по 15 секунд с запасом.
    let stream, request, timer, expiry;
    let retryStreamAt = 0;
    let staticOnly = false;

    function update(profile) {
        setStatus(profile?.status);
        if (profile?.avatar === null || digest.test(profile?.avatar)) {
            latest = profile;
            syncPhoto();
        }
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
            if (response.status === 404 && !latest) {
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
        stream = request = timer = null;
        setStatus("unknown");
    }

    function sync() {
        if (staticOnly || document.hidden || !navigator.onLine) return stop();
        if (!timer) connect();
    }

    document.addEventListener("vvevop:navigate", bindPage);
    document.addEventListener("visibilitychange", sync);
    window.addEventListener("pagehide", stop);
    window.addEventListener("pageshow", sync);
    window.addEventListener("offline", stop);
    window.addEventListener("online", sync);
    bindPage();
    sync();
})();
