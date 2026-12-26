(() => {
    const button = document.querySelector(".copy");
    const username = document.getElementById("username");
    const result = document.querySelector(".copy-result");
    const en = document.documentElement.lang === "en";
    let timer;

    if (!navigator.clipboard?.writeText) return;
    button.hidden = false;
    button.addEventListener("click", async () => {
        clearTimeout(timer);
        try {
            await navigator.clipboard.writeText(username.textContent);
            result.textContent = en ? "Copied" : "Скопировано";
        } catch {
            window.getSelection()?.selectAllChildren(username);
            result.textContent = en ? "Copy manually" : "Скопируй вручную";
        }
        timer = setTimeout(() => { result.textContent = ""; }, 2200);
    });
})();
