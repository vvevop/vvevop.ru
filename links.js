(() => {
    if (!navigator.clipboard?.writeText) return;
    let timer, attempt = 0;

    function setup() {
        ++attempt;
        clearTimeout(timer);
        const button = document.querySelector(".copy");
        if (!button) return;
        button.hidden = false;
        document.querySelector(".copy-result").textContent = "";
    }

    document.addEventListener("vvevop:navigate", setup);
    setup();
    document.addEventListener("click", async event => {
        if (!event.target.closest(".copy")) return;
        const username = document.getElementById("username");
        const result = document.querySelector(".copy-result");
        const en = document.documentElement.lang === "en";
        const id = ++attempt;
        clearTimeout(timer);
        try {
            await navigator.clipboard.writeText(username.textContent);
            if (id !== attempt) return;
            result.textContent = en ? "Copied" : "Скопировано";
        } catch {
            if (id !== attempt) return;
            window.getSelection()?.selectAllChildren(username);
            result.textContent = en ? "Copy manually" : "Скопируй вручную";
        }
        timer = setTimeout(() => { result.textContent = ""; }, 2200);
    });
})();
