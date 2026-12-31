/* LOGIN PAGE SCRIPT */

// Elementos del DOM
const DOM = {
    // Tabs
    loginTab: document.getElementById('loginTab'),
    registerTab: document.getElementById('registerTab'),
    
    // Login form elements
    loginFormContainer: document.getElementById('loginFormContainer'),
    loginForm: document.getElementById('loginForm'),
    emailInput: document.getElementById('email'),
    passwordInput: document.getElementById('password'),
    togglePasswordBtn: document.getElementById('togglePassword'),
    
    // Register form elements
    registerFormContainer: document.getElementById('registerFormContainer'),
    registerForm: document.getElementById('registerForm'),
    regFirstName: document.getElementById('regFirstName'),
    regLastName: document.getElementById('regLastName'),
    regEmail: document.getElementById('regEmail'),
    regPassword: document.getElementById('regPassword'),
    regConfirmPassword: document.getElementById('regConfirmPassword'),
    toggleRegPassword: document.getElementById('toggleRegPassword'),
    toggleRegConfirmPassword: document.getElementById('toggleRegConfirmPassword'),
    
    // Error modal
    errorModal: document.getElementById('errorModal'),
    errorMessage: document.getElementById('errorMessage'),
    closeModalBtn: document.getElementById('closeModalBtn'),
    closeErrorBtn: document.getElementById('closeErrorBtn'),
    
    // Success modal
    successModal: document.getElementById('successModal'),
    successMessage: document.getElementById('successMessage'),
    closeSuccessModalBtn: document.getElementById('closeSuccessModalBtn'),
    closeSuccessBtn: document.getElementById('closeSuccessBtn')
};

/* ===== MODAL FUNCTIONS ===== */

/* Muestra un mensaje de error */
function showError(message) {
    DOM.errorMessage.textContent = message;
    DOM.errorModal.classList.remove('hidden');
}

/* Cierra el modal de error */
function closeErrorModal() {
    DOM.errorModal.classList.add('hidden');
}

/* Muestra un mensaje de exito */
function showSuccess(message) {
    DOM.successMessage.textContent = message;
    DOM.successModal.classList.remove('hidden');
}

/* Cierra el modal de exito */
function closeSuccessModal() {
    DOM.successModal.classList.add('hidden');
}

/* ===== TAB FUNCTIONS ===== */

/* Cambia entre tabs de login y registro */
function switchTab(tabName) {
    if (tabName === 'login') {
        DOM.loginTab.classList.add('active');
        DOM.registerTab.classList.remove('active');
        DOM.loginFormContainer.classList.remove('hidden');
        DOM.registerFormContainer.classList.add('hidden');
        DOM.emailInput.focus();
    } else {
        DOM.loginTab.classList.remove('active');
        DOM.registerTab.classList.add('active');
        DOM.loginFormContainer.classList.add('hidden');
        DOM.registerFormContainer.classList.remove('hidden');
        DOM.regFirstName.focus();
    }
}

/* ===== PASSWORD TOGGLE FUNCTIONS ===== */

/* Toggle para mostrar/ocultar contrasena */
function createPasswordToggle(inputElement, toggleBtn) {
    return function() {
        const iconHide = toggleBtn.querySelector('.icon-hide');
        const iconShow = toggleBtn.querySelector('.icon-show');
        
        if (inputElement.type === 'password') {
            inputElement.type = 'text';
            iconHide.classList.add('hidden');
            iconShow.classList.remove('hidden');
            toggleBtn.title = 'Hide password';
        } else {
            inputElement.type = 'password';
            iconHide.classList.remove('hidden');
            iconShow.classList.add('hidden');
            toggleBtn.title = 'Show password';
        }
    };
}

/* ===== VALIDATION FUNCTIONS ===== */

/* Valida el formato de email */
function isValidEmail(email) {
    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    return emailRegex.test(email);
}

/* Valida el formulario de login antes de enviar */
function validateLoginForm(email, password) {
    if (!email || !password) {
        showError('Please fill in all fields.');
        return false;
    }
    
    if (!isValidEmail(email)) {
        showError('Please enter a valid email address.');
        return false;
    }
    
    if (password.length < 4) {
        showError('Password must be at least 4 characters long.');
        return false;
    }
    
    return true;
}

/* Valida el formulario de registro antes de enviar */
function validateRegisterForm(firstName, lastName, email, password, confirmPassword) {
    if (!firstName || !lastName || !email || !password || !confirmPassword) {
        showError('Please fill in all fields.');
        return false;
    }
    
    if (firstName.length < 2) {
        showError('First name must be at least 2 characters long.');
        return false;
    }
    
    if (lastName.length < 2) {
        showError('Last name must be at least 2 characters long.');
        return false;
    }
    
    if (!isValidEmail(email)) {
        showError('Please enter a valid email address.');
        return false;
    }
    
    if (password.length < 6) {
        showError('Password must be at least 6 characters long.');
        return false;
    }
    
    if (password !== confirmPassword) {
        showError('Passwords do not match.');
        return false;
    }
    
    return true;
}

/* ===== FORM HANDLERS ===== */

/* Maneja el envio del formulario de login */
async function handleLogin(e) {
    e.preventDefault();
    
    const email = DOM.emailInput.value.trim();
    const password = DOM.passwordInput.value;
    
    // Validar campos
    if (!validateLoginForm(email, password)) {
        return;
    }
    
    // Deshabilitar el formulario durante el proceso
    const submitBtn = DOM.loginForm.querySelector('button[type="submit"]');
    const originalBtnContent = submitBtn.innerHTML;
    submitBtn.disabled = true;
    submitBtn.innerHTML = `
        <svg class="btn-spinner" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M12 2a10 10 0 0 1 10 10" stroke-linecap="round"/>
        </svg>
        Signing in...
    `;
    
    try {
        // Llamar al API de autenticacion
        const response = await fetch('/api/login', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                email: email,
                password: password
            })
        });
        
        const data = await response.json();
        
        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Authentication failed');
        }
        
        // Guardar token JWT y datos del usuario usando SessionManager
        if (data.token) {
            SessionManager.setToken(data.token);
        }
        SessionManager.setUser(data.user);
        
        // Iniciar renovacion automatica de token
        SessionManager.startTokenRefresh();
        
        Logger.log('Login successful:', data.user.email);
        
        // Redirigir a la pagina principal
        window.location.href = './index.html';
        
    } catch (error) {
        console.error('Login error:', error);
        
        // Mostrar mensaje de error especifico
        if (error.message.includes('Invalid credentials')) {
            showError('Invalid email or password. Please try again.');
        } else if (error.message.includes('required')) {
            showError('Please fill in all required fields.');
        } else {
            showError('An error occurred during login. Please try again.');
        }
        
        // Restaurar el boton
        submitBtn.disabled = false;
        submitBtn.innerHTML = originalBtnContent;
    }
}

/* Maneja el envio del formulario de registro */
async function handleRegister(e) {
    e.preventDefault();
    
    const firstName = DOM.regFirstName.value.trim();
    const lastName = DOM.regLastName.value.trim();
    const email = DOM.regEmail.value.trim();
    const password = DOM.regPassword.value;
    const confirmPassword = DOM.regConfirmPassword.value;
    
    // Validar campos
    if (!validateRegisterForm(firstName, lastName, email, password, confirmPassword)) {
        return;
    }
    
    // Deshabilitar el formulario durante el proceso
    const submitBtn = DOM.registerForm.querySelector('button[type="submit"]');
    const originalBtnContent = submitBtn.innerHTML;
    submitBtn.disabled = true;
    submitBtn.innerHTML = `
        <svg class="btn-spinner" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M12 2a10 10 0 0 1 10 10" stroke-linecap="round"/>
        </svg>
        Creating account...
    `;
    
    try {
        // Llamar al API de registro
        const response = await fetch('/api/register', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                first_name: firstName,
                last_name: lastName,
                email: email,
                password: password,
                confirm_password: confirmPassword
            })
        });
        
        const data = await response.json();
        
        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Registration failed');
        }
        
        Logger.log('Registration successful:', email);
        
        // Limpiar formulario
        DOM.registerForm.reset();
        
        // Mostrar mensaje de exito
        showSuccess(data.message || 'Registration successful! Your account is pending approval by an administrator.');
        
        // Cambiar al tab de login despues de cerrar el modal
        setTimeout(() => {
            switchTab('login');
        }, 500);
        
    } catch (error) {
        console.error('Registration error:', error);
        showError(error.message || 'An error occurred during registration. Please try again.');
    } finally {
        // Restaurar el boton
        submitBtn.disabled = false;
        submitBtn.innerHTML = originalBtnContent;
    }
}

/* ===== EVENT LISTENERS ===== */

/* Inicializa los event listeners */
function initializeEventListeners() {
    // Tab switching
    DOM.loginTab.addEventListener('click', () => switchTab('login'));
    DOM.registerTab.addEventListener('click', () => switchTab('register'));
    
    // Submit del formulario de login
    DOM.loginForm.addEventListener('submit', handleLogin);
    
    // Submit del formulario de registro
    DOM.registerForm.addEventListener('submit', handleRegister);
    
    // Toggle de contrasena - Login
    DOM.togglePasswordBtn.addEventListener('click', createPasswordToggle(DOM.passwordInput, DOM.togglePasswordBtn));
    
    // Toggle de contrasena - Register
    DOM.toggleRegPassword.addEventListener('click', createPasswordToggle(DOM.regPassword, DOM.toggleRegPassword));
    DOM.toggleRegConfirmPassword.addEventListener('click', createPasswordToggle(DOM.regConfirmPassword, DOM.toggleRegConfirmPassword));
    
    // Modales de error
    DOM.closeModalBtn.addEventListener('click', closeErrorModal);
    DOM.closeErrorBtn.addEventListener('click', closeErrorModal);
    
    // Modales de exito
    DOM.closeSuccessModalBtn.addEventListener('click', closeSuccessModal);
    DOM.closeSuccessBtn.addEventListener('click', closeSuccessModal);
    
    // Click fuera del modal para cerrar
    DOM.errorModal.addEventListener('click', (e) => {
        if (e.target === DOM.errorModal) {
            closeErrorModal();
        }
    });
    
    DOM.successModal.addEventListener('click', (e) => {
        if (e.target === DOM.successModal) {
            closeSuccessModal();
        }
    });
    
    // Presionar Enter en los campos de login
    DOM.emailInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            DOM.passwordInput.focus();
        }
    });
    
    // Presionar Enter en los campos de registro
    DOM.regFirstName.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            DOM.regLastName.focus();
        }
    });
    
    DOM.regLastName.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            DOM.regEmail.focus();
        }
    });
    
    DOM.regEmail.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            DOM.regPassword.focus();
        }
    });
    
    DOM.regPassword.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            DOM.regConfirmPassword.focus();
        }
    });
    
    // Animacion de focus en los inputs
    const inputs = document.querySelectorAll('.form-input');
    inputs.forEach(input => {
        input.addEventListener('focus', function() {
            this.parentElement.classList.add('focused');
        });
        
        input.addEventListener('blur', function() {
            this.parentElement.classList.remove('focused');
        });
    });
    
    // Prevenir el pegado de espacios al inicio/final en emails
    DOM.emailInput.addEventListener('paste', (e) => {
        setTimeout(() => {
            DOM.emailInput.value = DOM.emailInput.value.trim();
        }, 10);
    });
    
    DOM.regEmail.addEventListener('paste', (e) => {
        setTimeout(() => {
            DOM.regEmail.value = DOM.regEmail.value.trim();
        }, 10);
    });
}

/* ===== SESSION MANAGEMENT ===== */

/* Verifica y muestra mensajes de sesion expirada */
function checkSessionMessages() {
    // Verificar si hay un mensaje de sesion expirada
    const loginMessage = sessionStorage.getItem('loginMessage');
    if (loginMessage) {
        // Mostrar el mensaje al usuario
        showError(loginMessage);
        // Limpiar el mensaje despues de mostrarlo
        sessionStorage.removeItem('loginMessage');
    }
}

/* Limpia datos de sesion residuales */
function clearResidualSession() {
    // Limpiar localStorage de sesion anterior
    localStorage.removeItem('user');
    localStorage.removeItem('isAuthenticated');
    localStorage.removeItem('authToken');
}

/* ===== INITIALIZATION ===== */

/* Inicializa la aplicacion */
function initApp() {
    Logger.log('Login page initialized');
    
    // Limpiar datos de sesion residuales (por si acaso)
    clearResidualSession();
    
    // Inicializar event listeners
    initializeEventListeners();
    
    // Verificar mensajes de sesion expirada
    checkSessionMessages();
    
    // Focus automatico en el primer campo
    DOM.emailInput.focus();
}

// Iniciar la aplicacion cuando el DOM este listo
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp);
} else {
    initApp();
}
