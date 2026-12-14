/**
 * Hermione Auth - Login/Register/Logout management
 */
window.Auth = (() => {
    let isRegisterMode = false;

    function showLogin() {
        const rememberEl = document.getElementById('login-remember');
        if (rememberEl) rememberEl.checked = API.getRememberMe();
        document.getElementById('login-screen').classList.remove('hidden');
        document.getElementById('app-screen').classList.add('hidden');
    }

    function showApp() {
        document.getElementById('login-screen').classList.add('hidden');
        document.getElementById('app-screen').classList.remove('hidden');
    }

    function toggleMode() {
        isRegisterMode = !isRegisterMode;
        const nameInput = document.getElementById('login-name');
        const nameLabel = document.getElementById('login-name-label');
        const btn = document.getElementById('login-btn');
        const toggleText = document.getElementById('toggle-mode-text');
        const toggleBtn = document.getElementById('toggle-mode-btn');

        if (isRegisterMode) {
            nameInput.style.display = 'block';
            nameLabel.style.display = 'block';
            btn.textContent = 'Criar Conta';
            toggleText.textContent = 'Já tem conta?';
            toggleBtn.textContent = 'Entrar';
        } else {
            nameInput.style.display = 'none';
            nameLabel.style.display = 'none';
            btn.textContent = 'Entrar';
            toggleText.textContent = 'Não tem conta?';
            toggleBtn.textContent = 'Criar conta';
        }
        hideError();
    }

    function showError(msg) {
        const el = document.getElementById('login-error');
        el.textContent = msg;
        el.classList.remove('hidden');
    }

    function hideError() {
        document.getElementById('login-error').classList.add('hidden');
    }

    async function handleLogin() {
        const email = document.getElementById('login-email').value.trim().toLowerCase();
        const password = document.getElementById('login-password').value;
        const name = document.getElementById('login-name').value.trim();
        const rememberEl = document.getElementById('login-remember');
        const rememberMe = rememberEl ? rememberEl.checked : true;

        if (!email || !password) {
            showError('Preencha email e senha.');
            return;
        }

        if (isRegisterMode && !name) {
            showError('Preencha seu nome.');
            return;
        }

        hideError();
        const btn = document.getElementById('login-btn');
        btn.disabled = true;
        btn.textContent = 'Aguarde...';

        try {
            let resp;
            if (isRegisterMode) {
                resp = await API.post('/auth/register', { email, password, name });
            } else {
                resp = await API.post('/auth/login', { email, password });
            }

            if (resp.ok) {
                const data = await resp.json();
                API.setTokens(data.access_token, data.refresh_token || null, rememberMe);
                showApp();
                window.App.init();
            } else {
                const err = await resp.json().catch(() => ({}));
                showError(err.detail || `Erro ${resp.status}: ${resp.statusText}`);
            }
        } catch (e) {
            showError('Erro de conexão. Verifique se o backend está rodando.');
        } finally {
            btn.disabled = false;
            btn.textContent = isRegisterMode ? 'Criar Conta' : 'Entrar';
        }
    }

    function logout() {
        API.clearToken();
        window.WS.disconnect();
        showLogin();
    }

    async function checkAuth() {
        if (API.isAuthenticated()) {
            showApp();
            return true;
        }
        // Try silent renewal if a refresh_token was saved (Remember Me)
        if (API.getRefreshToken()) {
            const refreshed = await API.refreshAccessToken();
            if (refreshed) {
                showApp();
                return true;
            }
        }
        showLogin();
        return false;
    }

    return { showLogin, showApp, toggleMode, handleLogin, logout, checkAuth };
})();
