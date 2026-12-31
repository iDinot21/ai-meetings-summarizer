/* AUDIO SUMMARIZER - MAIN SCRIPT */
/* Tamano de archivo */
// Verificar autenticación al cargar la página
// Utiliza SessionManager de api.js para gestión centralizada de sesión

function checkAuthentication() {
    // Usar SessionManager si está disponible (de api.js)
    if (typeof SessionManager !== 'undefined') {
        if (!SessionManager.isAuthenticated()) {
            SessionManager.clearSession();
            return false;
        }
        
        const userData = SessionManager.getUser();
        if (userData) {
            Logger.log('Usuario autenticado:', userData.email);
            displayUserInfo(userData);
            return true;
        }
        
        SessionManager.clearSession('Invalid session data');
        return false;
    }
    
    // Fallback al método tradicional si api.js no está cargado
    const isAuthenticated = localStorage.getItem('isAuthenticated');
    const user = localStorage.getItem('user');
    
    if (!isAuthenticated || !user) {
        window.location.href = './login.html';
        return false;
    }
    
    try {
        const userData = JSON.parse(user);
        Logger.log('Usuario autenticado:', userData.email);
        displayUserInfo(userData);
        return true;
    } catch (error) {
        console.error('Error al verificar autenticación:', error);
        localStorage.clear();
        window.location.href = './login.html';
        return false;
    }
}

/**
 * Wrapper de fetch con manejo automático de sesión expirada
 * Usa apiFetch de api.js si está disponible, de lo contrario usa fetch nativo
 * @param {string} url - URL del endpoint
 * @param {Object} options - Opciones de fetch
 * @returns {Promise<Response>}
 */

async function fetchWithAuth(url, options = {}) {
    // Usar apiFetch si está disponible (de api.js)
    if (typeof apiFetch === 'function') {
        return apiFetch(url, options);
    }
    
    // Fallback a fetch nativo con manejo básico de 401
    const response = await fetch(url, options);
    
    if (response.status === 401 || response.status === 403) {
        console.warn('Session expired or unauthorized');
        localStorage.removeItem('user');
        localStorage.removeItem('isAuthenticated');
        window.location.href = './login.html';
        throw new Error('Session expired');
    }
    
    return response;
}

// Mostrar información del usuario en la interfaz
function displayUserInfo(user) {
    // Mostrar el nombre del usuario en el header
    const userNameElement = document.getElementById('userName');
    if (userNameElement) {
        userNameElement.textContent = `${user.first_name} ${user.last_name}`;
    }
    
    // Poblar información del usuario en el sidebar
    populateSidebarUserInfo(user);
    
    // Crear menú de navegación del sidebar
    createSidebarNav(user);
    
    Logger.log(`Bienvenido, ${user.first_name} ${user.last_name}`);
}

// Poblar información del usuario en el sidebar
function populateSidebarUserInfo(user) {
    if (!DOM.sidebarUserCard) return;
    
    const roleNames = {
        0: { name: 'Admin', class: 'badge-admin' },
        1: { name: 'Supervisor', class: 'badge-supervisor' },
        2: { name: 'User', class: 'badge-user' }
    };
    
    const role = roleNames[user.role] || roleNames[2];
    const initials = `${user.first_name.charAt(0)}${user.last_name.charAt(0)}`.toUpperCase();
    
    DOM.sidebarUserCard.innerHTML = `
        <div class="sidebar-user-avatar">
            <svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                <circle cx="12" cy="7" r="4"></circle>
            </svg>
        </div>
        <div class="sidebar-user-name">${user.first_name} ${user.last_name}</div>
        <span class="role-badge ${role.class}">
            ${role.name}
        </span>
    `;
}

// Cargar agentes disponibles para el usuario
async function loadUserAgents() {
    try {
        const user = JSON.parse(localStorage.getItem('user'));
        if (!user) return;
        
        const params = new URLSearchParams({
            only_active: 'true'
        });
        const response = await apiFetch(`/api/agents?${params.toString()}`);
        
        if (!response.ok) {
            throw new Error('Failed to load agents');
        }
        
        const data = await response.json();
        
        if (data.success && data.agents) {
            AppState.availableAgents = data.agents;
            populateAgentSelector(data.agents);
        }
        
    } catch (error) {
        console.error('Error loading agents:', error);
        if (DOM.agentSelect) {
            DOM.agentSelect.innerHTML = '<option value="">No agents available</option>';
        }
        if (DOM.agentDescription) {
            DOM.agentDescription.textContent = 'Could not load agents';
        }
    }
}

// Poblar el selector de agentes
function populateAgentSelector(agents) {
    if (!DOM.agentSelect) return;
    
    DOM.agentSelect.innerHTML = '';
    
    if (agents.length === 0) {
        DOM.agentSelect.innerHTML = `<option value="">Select an agent to see details</option>`;
        DOM.agentDescription.textContent = 'Select an agent to see details';
        return;
    }
    
    // Agregar opción por defecto
    const defaultOption = document.createElement('option');
    defaultOption.value = '';
    defaultOption.textContent = 'Default Model';
    DOM.agentSelect.appendChild(defaultOption);
    
    // Agregar agentes
    agents.forEach(agent => {
        const option = document.createElement('option');
        option.value = agent.id;
        option.textContent = `${agent.name} (${agent.provider.toUpperCase()} - ${agent.model_name || 'Default Model'})`;
        option.dataset.description = agent.description || 'Select an agent to see details';
        option.dataset.provider = agent.provider;
        option.dataset.model = agent.model_name || 'Default Model';
        DOM.agentSelect.appendChild(option);
    });
    
    // Actualizar descripción inicial
    updateAgentDescription();
}

// Actualizar descripción del agente seleccionado
function updateAgentDescription() {
    if (!DOM.agentSelect || !DOM.agentDescription) return;
    
    const selectedOption = DOM.agentSelect.options[DOM.agentSelect.selectedIndex];
    
    if (!selectedOption || !selectedOption.value) {
        DOM.agentDescription.textContent = 'Generate a standard summary of the meeting';
        AppState.selectedAgent = null;
        return;
    }
    
    const agentId = parseInt(selectedOption.value);
    const agent = AppState.availableAgents.find(a => a.id === agentId);
    
    if (agent) {
        AppState.selectedAgent = agent;
        const description = agent.description || 'Brief description of this agent\'s purpose';
        const model = agent.model_name || 'Default Model';
        const provider = agent.provider.toUpperCase();
        
        DOM.agentDescription.innerHTML = `
            <strong>${agent.name}</strong><br>
            <span style="color: var(--primary-color);">${provider} - ${model}</span><br>
            ${description}
        `;
    }
}

// Crear menú de navegación del sidebar
function createSidebarNav(user) {
    if (!DOM.sidebarNav) return;
    
    // Detectar la página actual
    const currentPage = window.location.pathname.split('/').pop() || 'index.html';
    const isIndexPage = currentPage === 'index.html' || currentPage === '';
    const isAgentsPage = currentPage === 'agents.html';
    const isUsersPage = currentPage === 'users.html';
    const isTeamsPage = currentPage === 'teams.html';
    const isRecordingsPage = currentPage === 'recordings.html';
    
    const menuItems = [];
    
    // SECCIÓN PRINCIPAL - Común para todos los roles
    
    // Summarizer - Prioridad 1
    menuItems.push({
        icon: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/></svg>',
        label: 'Summarizer',
        active: isIndexPage,
        href: './index.html',
        action: () => window.location.href = './index.html'
    });

    // Recordings - Prioridad 1
    menuItems.push({
        icon: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon><path d="M15.54 8.46a5 5 0 0 1 0 7.07"></path></svg>',
        label: 'Recordings',
        active: isRecordingsPage,
        href: './recordings.html',
        action: () => window.location.href = './recordings.html'
    });
    
    // ADMIN (role = 0) - Acceso total
    if (user.role === 0) {
        // My Agents
        menuItems.push({
            icon: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2L2 7l10 5 10-5-10-5z"></path><path d="M2 17l10 5 10-5"></path><path d="M2 12l10 5 10-5"></path></svg>',
            label: 'My Agents',
            active: isAgentsPage,
            href: './agents.html',
            action: () => window.location.href = './agents.html'
        });
        
        menuItems.push({ groupTitle: 'Administration' });
        
        // Users
        menuItems.push({
            icon: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path><circle cx="12" cy="7" r="4"></circle></svg>',
            label: 'Users',
            active: isUsersPage,
            href: './users.html',
            action: () => window.location.href = './users.html'
        });
        
        // Teams
        menuItems.push({
            icon: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path><circle cx="9" cy="7" r="4"></circle><path d="M23 21v-2a4 4 0 0 0-3-3.87"></path><path d="M16 3.13a4 4 0 0 1 0 7.75"></path></svg>',
            label: 'Teams',
            active: isTeamsPage,
            href: './teams.html',
            action: () => window.location.href = './teams.html'
        });
    }
    
    // SUPERVISOR (role = 1) - Gestión de equipos
    else if (user.role === 1) {
        menuItems.push({ groupTitle: 'Teams' });
        
        // My Teams
        menuItems.push({
            icon: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path><circle cx="9" cy="7" r="4"></circle><path d="M23 21v-2a4 4 0 0 0-3-3.87"></path><path d="M16 3.13a4 4 0 0 1 0 7.75"></path></svg>',
            label: 'My Teams',
            active: isTeamsPage,
            href: './teams.html',
            action: () => window.location.href = './teams.html'
        });
    }
    
    // USUARIO GENERAL (role = 2) - Acceso básico
    else if (user.role === 2) {
        menuItems.push({ groupTitle: 'Teams' });
        
        // My Teams
        menuItems.push({
            icon: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path><circle cx="9" cy="7" r="4"></circle><path d="M23 21v-2a4 4 0 0 0-3-3.87"></path><path d="M16 3.13a4 4 0 0 1 0 7.75"></path></svg>',
            label: 'My Teams',
            active: isTeamsPage,
            href: './teams.html',
            action: () => window.location.href = './teams.html'
        });
    }
    
    // SECCIÓN MY ACCOUNT - Común para todos los roles
    menuItems.push({ groupTitle: 'My Account' });
    
    menuItems.push({
        icon: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect><path d="M7 11V7a5 5 0 0 1 10 0v4"></path></svg>',
        label: 'Change Password',
        active: false,
        href: '#',
        action: openChangePasswordModal
    });
    
    menuItems.push({
        icon: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"></path><polyline points="16 17 21 12 16 7"></polyline><line x1="21" y1="12" x2="9" y2="12"></line></svg>',
        label: 'Logout',
        active: false,
        href: '#',
        action: logout
    });
    
    // Generar HTML del menú
    let navHTML = '';
    menuItems.forEach(item => {
        if (item.groupTitle) {
            navHTML += `<div class="nav-group-title">${item.groupTitle}</div>`;
        } else {
            navHTML += `
                <a href="${item.href || '#'}" class="nav-item ${item.active ? 'active' : ''}" data-action="${item.label}">
                    <span class="nav-item-icon">${item.icon}</span>
                    <span>${item.label}</span>
                </a>
            `;
        }
    });
    
    DOM.sidebarNav.innerHTML = navHTML;
    
    // Agregar event listeners a los items del menú
    DOM.sidebarNav.querySelectorAll('.nav-item').forEach((item, index) => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            const action = menuItems.filter(m => !m.groupTitle)[index].action;
            if (action) action();
            closeSidebar();
        });
    });
}

// Funciones para manejar el sidebar
function toggleSidebar() {
    if (DOM.sidebar && DOM.sidebarOverlay) {
        DOM.sidebar.classList.toggle('open');
        
        if (DOM.sidebar.classList.contains('open')) {
            DOM.sidebarOverlay.classList.remove('hidden');
            setTimeout(() => {
                DOM.sidebarOverlay.classList.add('visible');
            }, 10);
        } else {
            DOM.sidebarOverlay.classList.remove('visible');
            setTimeout(() => {
                DOM.sidebarOverlay.classList.add('hidden');
            }, 300);
        }
    }
}

function closeSidebar() {
    if (DOM.sidebar && DOM.sidebarOverlay) {
        DOM.sidebar.classList.remove('open');
        DOM.sidebarOverlay.classList.remove('visible');
        setTimeout(() => {
            DOM.sidebarOverlay.classList.add('hidden');
        }, 300);
    }
}

// Función para cerrar sesión
function logout() {
    localStorage.removeItem('isAuthenticated');
    localStorage.removeItem('user');
    window.location.href = './login.html';
}

// Toggle del menú de usuario
function toggleUserMenu(e) {
    e.stopPropagation();
    DOM.userDropdown.classList.toggle('hidden');
}

// Cerrar menú de usuario
function closeUserMenu() {
    if (DOM.userDropdown) {
        DOM.userDropdown.classList.add('hidden');
    }
}

// Garantiza que el modal de cambio de contraseña exista en el DOM
function ensureChangePasswordModal() {
    if (!document.body) {
        return;
    }

    if (!document.getElementById('changePasswordModal')) {
        const modalTemplate = `
        <div class="modal hidden" id="changePasswordModal">
            <div class="modal-content">
                <div class="modal-header">
                    <h3>Change Password</h3>
                    <button class="btn-close" id="closeChangePasswordModalBtn">&times;</button>
                </div>
                <div class="modal-body">
                    <form id="changePasswordForm">
                        <div class="form-group">
                            <label for="currentPassword" class="form-label">Current Password</label>
                            <div class="password-input-wrapper">
                                <input 
                                    type="password" 
                                    id="currentPassword" 
                                    name="currentPassword" 
                                    class="form-input" 
                                    required
                                    autocomplete="current-password"
                                >
                                <button type="button" class="btn-toggle-password" data-target="currentPassword" title="Show password">
                                    <svg class="icon-hide" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
                                        <circle cx="12" cy="12" r="3"></circle>
                                    </svg>
                                    <svg class="icon-show hidden" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path>
                                        <line x1="1" y1="1" x2="23" y2="23"></line>
                                    </svg>
                                </button>
                            </div>
                        </div>
                        <div class="form-group">
                            <label for="newPassword" class="form-label">New Password</label>
                            <div class="password-input-wrapper">
                                <input 
                                    type="password" 
                                    id="newPassword" 
                                    name="newPassword" 
                                    class="form-input" 
                                    required
                                    autocomplete="new-password"
                                >
                                <button type="button" class="btn-toggle-password" data-target="newPassword" title="Show password">
                                    <svg class="icon-hide" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
                                        <circle cx="12" cy="12" r="3"></circle>
                                    </svg>
                                    <svg class="icon-show hidden" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path>
                                        <line x1="1" y1="1" x2="23" y2="23"></line>
                                    </svg>
                                </button>
                            </div>
                        </div>
                        <div class="form-group">
                            <label for="confirmPassword" class="form-label">Confirm New Password</label>
                            <div class="password-input-wrapper">
                                <input 
                                    type="password" 
                                    id="confirmPassword" 
                                    name="confirmPassword" 
                                    class="form-input" 
                                    required
                                    autocomplete="new-password"
                                >
                                <button type="button" class="btn-toggle-password" data-target="confirmPassword" title="Show password">
                                    <svg class="icon-hide" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
                                        <circle cx="12" cy="12" r="3"></circle>
                                    </svg>
                                    <svg class="icon-show hidden" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path>
                                        <line x1="1" y1="1" x2="23" y2="23"></line>
                                    </svg>
                                </button>
                            </div>
                        </div>
                    </form>
                </div>
                <div class="modal-footer">
                    <button class="btn btn-secondary" id="cancelChangePasswordBtn">Cancel</button>
                    <button class="btn btn-primary" id="submitChangePasswordBtn">Change Password</button>
                </div>
            </div>
        </div>
        `;

        document.body.insertAdjacentHTML('beforeend', modalTemplate);
    }

    DOM.changePasswordModal = document.getElementById('changePasswordModal');
    DOM.closeChangePasswordModalBtn = document.getElementById('closeChangePasswordModalBtn');
    DOM.cancelChangePasswordBtn = document.getElementById('cancelChangePasswordBtn');
    DOM.submitChangePasswordBtn = document.getElementById('submitChangePasswordBtn');
    DOM.changePasswordForm = document.getElementById('changePasswordForm');
}

// Abrir modal de cambio de contraseña
function openChangePasswordModal() {
    closeUserMenu();
    if (!DOM.changePasswordModal || !DOM.changePasswordForm) {
        console.warn('Change password modal elements not found in DOM');
        return;
    }
    DOM.changePasswordModal.classList.remove('hidden');
    DOM.changePasswordForm.reset();
}

// Cerrar modal de cambio de contraseña
function closeChangePasswordModal() {
    if (!DOM.changePasswordModal || !DOM.changePasswordForm) {
        return;
    }
    DOM.changePasswordModal.classList.add('hidden');
    DOM.changePasswordForm.reset();
}

// Manejar cambio de contraseña
async function handleChangePassword() {
    const currentPassword = document.getElementById('currentPassword').value;
    const newPassword = document.getElementById('newPassword').value;
    const confirmPassword = document.getElementById('confirmPassword').value;
    
    // Validaciones
    if (!currentPassword || !newPassword || !confirmPassword) {
        showError('Please fill in all fields');
        return;
    }
    
    if (newPassword.length < 4) {
        showError('New password must be at least 4 characters long');
        return;
    }
    
    if (newPassword !== confirmPassword) {
        showError('New passwords do not match');
        return;
    }
    
    // Obtener el usuario actual
    const user = JSON.parse(localStorage.getItem('user'));
    if (!user) {
        showError('User not found');
        return;
    }
    
    // Deshabilitar el botón durante el proceso
    const submitBtn = DOM.submitChangePasswordBtn;
    const originalBtnContent = submitBtn.innerHTML;
    submitBtn.disabled = true;
    submitBtn.innerHTML = `
        <svg class="btn-spinner" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M12 2a10 10 0 0 1 10 10" stroke-linecap="round"/>
        </svg>
        Changing...
    `;
    
    try {
        const response = await fetch('/api/change-password', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                email: user.email,
                current_password: currentPassword,
                new_password: newPassword
            })
        });
        
        const data = await response.json();
        
        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to change password');
        }
        
        // Cerrar el modal y mostrar mensaje de éxito
        closeChangePasswordModal();
        showSuccessMessage('Password changed successfully');
        
    } catch (error) {
        console.error('Change password error:', error);
        
        // Mostrar mensaje de error específico
        if (error.message.includes('Current password is incorrect')) {
            showError('Current password is incorrect');
        } else if (error.message.includes('at least 4 characters')) {
            showError('New password must be at least 4 characters long');
        } else {
            showError('An error occurred while changing password');
        }
        
        // Restaurar el botón
        submitBtn.disabled = false;
        submitBtn.innerHTML = originalBtnContent;
    }
}

// Nota: showSuccessMessage se usa de utils.js (toast global)

// Estado global de la aplicación
const AppState = {
    currentAudioFile: null,
    audioURL: null,
    remoteAudioURL: null, // URL remota (S3) para archivos que no están descargados localmente
    isProcessing: false,
    lastResult: null,
    audioRecorder: null,
    isRecording: false,
    recordingStartTime: null,
    recordingTimer: null,
    recordingType: null, // 'microphone', 'system', 'both'
    availableAgents: [], // Lista de agentes disponibles
    selectedAgent: null, // Agente seleccionado
    // Datos del último procesamiento para reutilización
    lastProcessedFile: null, // Nombre del archivo procesado
    lastRecordingId: null, // ID de la grabación en BD
    lastTranscription: null, // Texto de la transcripción
    lastDialogues: null, // Diálogos estructurados
    lastLanguage: null, // Idioma usado en la transcripcion
    lastAgentId: null, // ID del ultimo agente usado
    lastIsDuplicate: false, // Indica si el ultimo procesamiento detecto un duplicado
    availableSummaries: [], // Lista de todos los resumenes disponibles para el recording actual
    maxUploadBytes: 100 * 1024 * 1024,
    maxUploadMB: 100,
    recordingDisplayName: null, // nombre completo (base+ext) para mostrar/mandar
    recordingBaseName: null,    // nombre sin extensión
    recordingExt: null,         // extensión con punto (ej: .mp3)
    // Participantes de la reunión
    participants: [], // Array de participantes: { id, name, email, is_internal }
    availableUsers: [], // Cache de usuarios disponibles
    participantsSearchTimeout: null
};

// Elementos del DOM
const DOM = {
    // Upload Section
    uploadBox: document.getElementById('uploadBox'),
    fileInput: document.getElementById('fileInput'),
    selectFileBtn: document.getElementById('selectFileBtn'),
    recordBtn: document.getElementById('recordBtn'),
    audioPreview: document.getElementById('audioPreview'),
    previewContainer: document.getElementById('previewContainer'),
    recordingNameInput: document.getElementById('recordingNameInput'),
    processBtn: document.getElementById('processBtn'),
    languageSelect: document.getElementById('languageSelect'),
    teamSelect: document.getElementById('teamSelect'),
    agentSelect: document.getElementById('agentSelect'),
    agentDescription: document.getElementById('agentDescription'),
    removeAudioBtn: document.getElementById('removeAudioBtn'),
    participantsInput: document.getElementById('participantsInput'),
    participantsList: document.getElementById('participantsList'),
    participantsSuggestions: document.getElementById('participantsSuggestions'),
    participantsDropdownBtn: document.getElementById('participantsDropdownBtn'),
    
    // Preview Section
    summaryViewer: document.getElementById('summaryViewer'),
    summaryPlaceholder: document.getElementById('summaryPlaceholder'),
    loadingSkeleton: document.getElementById('loadingSkeleton'),
    loadingStatusText: document.getElementById('loadingStatusText'),
    
    // Modals
    errorModal: document.getElementById('errorModal'),
    errorMessage: document.getElementById('errorMessage'),
    closeModalBtn: document.getElementById('closeModalBtn'),
    closeErrorBtn: document.getElementById('closeErrorBtn'),
    recordTypeModal: document.getElementById('recordTypeModal'),
    closeRecordTypeModalBtn: document.getElementById('closeRecordTypeModalBtn'),
    
    // User Menu
    btnUserMenu: document.getElementById('btnUserMenu'),
    userDropdown: document.getElementById('userDropdown'),
    btnChangePassword: document.getElementById('btnChangePassword'),
    btnLogout: document.getElementById('btnLogout'),
    changePasswordModal: document.getElementById('changePasswordModal'),
    closeChangePasswordModalBtn: document.getElementById('closeChangePasswordModalBtn'),
    cancelChangePasswordBtn: document.getElementById('cancelChangePasswordBtn'),
    submitChangePasswordBtn: document.getElementById('submitChangePasswordBtn'),
    changePasswordForm: document.getElementById('changePasswordForm'),
    
    // Chat
    chatFooterStatic: document.getElementById('chatFooterStatic'),
    chatInput: document.getElementById('chatInput'),
    sendChatBtn: document.getElementById('sendChatBtn'),
    chatMessagesContainer: document.getElementById('chatMessagesContainer'),
    
    // Sidebar
    sidebar: document.getElementById('appSidebar'),
    sidebarOverlay: document.getElementById('sidebarOverlay'),
    sidebarToggleBtn: document.getElementById('sidebarToggleBtn'),
    sidebarUserCard: document.getElementById('sidebarUserCard'),
    sidebarNav: document.getElementById('sidebarNav')
};

/* UTILIDADES */
/* Genera HTML de spinner con texto */
function createSpinnerHTML(text) {
    return `
        <svg class="btn-spinner" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M12 2a10 10 0 0 1 10 10" stroke-linecap="round"/>
        </svg>
        ${text}
    `;
}

// translate function removed - all text is now in English

/* Skeleton Loader Functions */
function renderSummarySkeleton(message) {
    const statusText = message || 'Preparing...';
    if (!DOM.summaryViewer) return;
    DOM.summaryViewer.innerHTML = `
        <div class="summary-loading-state">
            <div class="skeleton-loader">
                <div class="skeleton-line title"></div>
                <div class="skeleton-line"></div>
                <div class="skeleton-line"></div>
                <div class="skeleton-line short"></div>
                <div class="skeleton-line"></div>
                <div class="skeleton-line short"></div>
                <div id="loadingStatusText" class="loading-status">${statusText}</div>
            </div>
        </div>
    `;
    DOM.loadingStatusText = document.getElementById('loadingStatusText');
}

function renderSummaryPlaceholder() {
    if (!DOM.summaryViewer) return;
    const title = 'Ready to summarize';
    const description = 'Upload an audio file or start recording to generate insights.';
    const hint = 'Your summary will appear here';
    DOM.summaryViewer.innerHTML = `
        <div class="summary-placeholder">
            <svg width="80" height="80" viewBox="0 0 24 24" fill="none" stroke="#cbd5e1" stroke-width="1.5">
                <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                <polyline points="14 2 14 8 20 8"></polyline>
                <line x1="16" y1="13" x2="8" y2="13"></line>
                <line x1="16" y1="17" x2="8" y2="17"></line>
                <line x1="10" y1="9" x2="8" y2="9"></line>
            </svg>
            <h3>${title}</h3>
            <p>${description}</p>
            <span class="placeholder-hint">${hint}</span>
        </div>
    `;
    DOM.summaryPlaceholder = DOM.summaryViewer.querySelector('.summary-placeholder');
}

function showLoadingSkeleton(initialMessage) {
    const message = initialMessage || 'Preparing...';
    renderSummarySkeleton(message);
}

function updateLoadingMessage(message) {
    if (DOM.loadingStatusText) {
        // Fade out
        DOM.loadingStatusText.style.opacity = '0';
        DOM.loadingStatusText.style.transform = 'translateY(-10px)';
        
        setTimeout(() => {
            if (DOM.loadingStatusText) {
                DOM.loadingStatusText.textContent = message;
                // Fade in
                DOM.loadingStatusText.style.opacity = '1';
                DOM.loadingStatusText.style.transform = 'translateY(0)';
            }
        }, 300);
    }
}

function hideLoadingSkeleton() {
    DOM.loadingStatusText = null;
}

// Nota: formatFileSize ahora está en utils.js

/* Obtiene configuración pública del backend */
async function loadServerConfig() {
    try {
        const response = await fetch('/api/config');
        if (!response.ok) {
            throw new Error('Failed to load server config');
        }
        const data = await response.json();

        if (typeof data.max_upload_bytes === 'number') {
            AppState.maxUploadBytes = data.max_upload_bytes;
        }
        if (typeof data.max_upload_mb === 'number') {
            AppState.maxUploadMB = data.max_upload_mb;
        } else {
            AppState.maxUploadMB = Math.round(AppState.maxUploadBytes / (1024 * 1024));
        }
    } catch (error) {
        console.warn('No se pudo cargar la configuración del servidor, usando valores por defecto.', error);
    }
}

// Nota: formatDuration ahora está en utils.js

/* Valida si el archivo es de audio o video */
function isValidAudioFile(file) {
    const validTypes = [
        // Tipos de audio
        'audio/mpeg',       // .mp3
        'audio/wav',        // .wav
        'audio/wave',       // .wav
        'audio/x-wav',      // .wav
        'audio/mp4',        // .m4a
        'audio/x-m4a',      // .m4a
        'audio/ogg',        // .ogg
        'audio/flac',       // .flac
        'audio/x-flac',     // .flac
        'audio/aac',        // .aac
        'audio/x-ms-wma',   // .wma
        'audio/webm',       // .webm
        // Tipos de video
        'video/mp4',        // .mp4
        'video/x-msvideo',  // .avi
        'video/quicktime',  // .mov
        'video/x-matroska', // .mkv
        'video/x-flv',      // .flv
        'video/x-ms-wmv',   // .wmv
        'video/webm',       // .webm
        'video/mpeg',       // .mpeg
        'video/3gpp',       // .3gp
        'video/mp2t'        // .ts
    ];
    
    const validExtensions = [
        '.mp3', '.wav', '.m4a', '.ogg', '.flac', '.aac', '.wma', '.webm', '.weba', '.opus', // Audio
        '.mp4', '.avi', '.mov', '.mkv', '.flv', '.wmv', '.mpeg', '.mpg', '.3gp', '.m4v', '.ts' // Video
    ];
    const fileExtension = file.name.toLowerCase().slice(file.name.lastIndexOf('.'));
    
    return validTypes.includes(file.type) || validExtensions.includes(fileExtension);
}

/* Muestra un mensaje de error */
function showError(message) {
    DOM.errorMessage.textContent = message;
    DOM.errorModal.classList.remove('hidden');
}

/* Cierra el modal de error */
function closeErrorModal() {
    DOM.errorModal.classList.add('hidden');
}

/* Obtiene la duración del archivo de audio */
function getAudioDuration(file) {
    return new Promise((resolve) => {
        const audio = new Audio();
        audio.preload = 'metadata';
        
        audio.onloadedmetadata = () => {
            URL.revokeObjectURL(audio.src);
            resolve(audio.duration);
        };
        
        audio.onerror = () => {
            resolve(null);
        };
        
        audio.src = URL.createObjectURL(file);
    });
}

/* MANEJO DE ARCHIVOS DE AUDIO Y VIDEO */
/* Procesa el archivo de audio o video seleccionado */
async function handleAudioFile(file) {
    // Validar tipo de archivo
    if (!isValidAudioFile(file)) {
        showError('Invalid file type. Please select an audio or video file (Supported: MP3, WAV, M4A, OGG, FLAC, AAC, WEBM, MP4, AVI, MOV, MKV, etc.).');
        return;
    }
    
    // Validar tamaño según configuración del backend
    const maxSize = AppState.maxUploadBytes || (100 * 1024 * 1024);
    if (file.size > maxSize) {
        const limitMB = AppState.maxUploadMB || Math.round(maxSize / (1024 * 1024));
        showError(`File is too large. Maximum size is ${limitMB}MB.`);
        return;
    }
    
    // Si ya hay un archivo cargado, limpiar
    if (AppState.currentAudioFile) {
        clearCurrentAudio();
    }
    
    // Guardar el archivo en el estado
    AppState.currentAudioFile = file;
    AppState.audioURL = URL.createObjectURL(file);

    // Determinar nombre base y extensión seguros
    const parts = splitNameAndExt(file.name);
    const extFromMime = guessExtFromMime(file.type);
    AppState.recordingBaseName = parts.base || 'recording';
    AppState.recordingExt = parts.ext || extFromMime || '';
    AppState.recordingDisplayName = `${AppState.recordingBaseName}${AppState.recordingExt}`;
    
    // Obtener duración del audio
    const duration = await getAudioDuration(file);
    
    // Mostrar el archivo en preview
    displayAudioPreview(file, duration);
    
    // Mostrar la sección de preview
    DOM.audioPreview.classList.remove('hidden');

    // Prellenar el nombre editable de la grabación (solo base, sin extensión)
    if (DOM.recordingNameInput) {
        DOM.recordingNameInput.value = AppState.recordingBaseName;
    }
}

// Nota: splitNameAndExt ahora está en utils.js

function guessExtFromMime(mimeType) {
    if (!mimeType) return '';
    const map = {
        'audio/mpeg': '.mp3',
        'audio/mp3': '.mp3',
        'audio/wav': '.wav',
        'audio/x-wav': '.wav',
        'audio/flac': '.flac',
        'audio/x-flac': '.flac',
        'audio/ogg': '.ogg',
        'audio/mp4': '.m4a',
        'audio/aac': '.aac',
        'audio/webm': '.webm'
    };
    return map[mimeType.toLowerCase()] || '';
}

/* Muestra el archivo de audio en preview */
function displayAudioPreview(file, duration, directUrl = null) {
    DOM.previewContainer.innerHTML = '';
    
    // Usar la URL directa si está disponible (para archivos en S3), si no, usar el blob URL
    const audioSrc = directUrl || AppState.audioURL;
    const mimeType = file.type || 'audio/flac';
    
    // Crear elemento de audio simplificado
    const audioItem = document.createElement('div');
    audioItem.className = 'audio-preview-wrapper';
    audioItem.innerHTML = `
        <div class="audio-player-container">
            <audio controls class="audio-player">
                <source src="${audioSrc}" type="${mimeType}">
                Your browser does not support the audio element.
            </audio>
        </div>
    `;
    
    DOM.previewContainer.appendChild(audioItem);
}

/* Limpia el audio actual */
function clearCurrentAudio() {
    // Revocar URL del objeto (solo si es un blob URL local)
    if (AppState.audioURL && AppState.audioURL.startsWith('blob:')) {
        URL.revokeObjectURL(AppState.audioURL);
    }
    AppState.audioURL = null;
    AppState.remoteAudioURL = null;
    
    AppState.currentAudioFile = null; // Limpiar estado
    AppState.recordingDisplayName = null;
    AppState.recordingBaseName = null;
    AppState.recordingExt = null;
    
    // Limpiar datos de reutilización ya que cambió el archivo
    AppState.lastProcessedFile = null;
    AppState.lastRecordingId = null;
    AppState.lastTranscription = null;
    AppState.lastDialogues = null;
    AppState.lastLanguage = null;
    AppState.lastAgentId = null;
    
    // Limpiar participantes
    clearParticipants();
    
    // Limpiar UI
    DOM.previewContainer.innerHTML = '';
    DOM.audioPreview.classList.add('hidden');
    
    DOM.fileInput.value = ''; // Reset input
    if (DOM.recordingNameInput) {
        DOM.recordingNameInput.value = '';
    }
}

/* FUNCIONES DE GRABACIÓN */
/* Inicia la grabacion de audio segun el tipo seleccionado */
async function startRecording(recordingType) {
    try {
        // Verificar soporte del navegador antes de iniciar
        const support = AudioRecorder.checkBrowserSupport();
        
        if (!support.isSecureContext && (recordingType === 'system' || recordingType === 'both')) {
            throw new Error('System audio capture requires HTTPS. Please access the site via a secure connection.');
        }
        
        if ((recordingType === 'system' || recordingType === 'both') && !support.getDisplayMedia) {
            throw new Error('Your browser does not support system audio capture. Please use Chrome or Microsoft Edge.');
        }

        // Si ya hay un archivo cargado, limpiar
        if (AppState.currentAudioFile) {
            clearCurrentAudio();
        }

        AppState.recordingType = recordingType;
        AppState.isRecording = true;
        AppState.recordingStartTime = Date.now();

        // Actualizar UI del boton
        DOM.recordBtn.classList.add('recording');
        DOM.recordBtn.title = 'Click to stop recording';
        
        // Cambiar icono a cuadrado de detener
        DOM.recordBtn.innerHTML = `
            <svg viewBox="0 0 24 24" fill="currentColor">
                <rect x="6" y="6" width="12" height="12" rx="2" ry="2"/>
            </svg>
        `;
        
        // Deshabilitar otros controles durante la grabacion
        DOM.selectFileBtn.disabled = true;
        DOM.fileInput.disabled = true;

        // Usar el AudioRecorder unificado para todos los tipos
        if (!AppState.audioRecorder) {
            AppState.audioRecorder = new AudioRecorder();
        }
        
        // Configurar callback para cuando el usuario detiene compartir pantalla
        AppState.audioRecorder.setOnTrackEnded(() => {
            if (AppState.isRecording) {
                Logger.log('Audio track ended by user action, stopping recording...');
                stopRecording();
            }
        });
        
        const result = await AppState.audioRecorder.startRecording(recordingType);
        Logger.log('Recording started:', result);
        
        // Mostrar info adicional si es captura de sistema
        if (recordingType === 'system' || recordingType === 'both') {
            if (!result.hasSystemAudio && recordingType === 'both') {
                Logger.log('Warning: System audio not available, recording microphone only');
            }
        }

        updateRecordingTimer(); // Mostrar indicador de tiempo de grabacion

    } catch (error) {
        console.error('Error starting recording:', error);
        const errorMessage = AudioRecorder.getErrorMessage ? 
            AudioRecorder.getErrorMessage(error) : 
            (error.message || 'Error starting recording');
        showError(errorMessage);
        AppState.isRecording = false;
        AppState.recordingType = null;
        
        // Restaurar el boton en caso de error
        restoreRecordButton();
    }
}

/* Detiene la grabacion de audio */
async function stopRecording() {
    try {
        if (!AppState.isRecording) {
            return;
        }

        // Detener el timer
        if (AppState.recordingTimer) {
            clearInterval(AppState.recordingTimer);
            AppState.recordingTimer = null;
        }

        let audioFile, duration;

        // Usar el AudioRecorder unificado para todos los tipos
        if (!AppState.audioRecorder) {
            throw new Error('No audio recorder found');
        }
        
        const audioBlob = await AppState.audioRecorder.stopRecording();
        
        // Determinar extension y tipo MIME basado en el formato real
        const mimeType = audioBlob.type || 'audio/webm';
        let extension = 'webm';
        if (mimeType.includes('ogg')) extension = 'ogg';
        else if (mimeType.includes('mp4')) extension = 'mp4';
        else if (mimeType.includes('wav')) extension = 'wav';
        
        // Convertir blob a File
        const fileName = `recording_${new Date().toISOString().replace(/[:.]/g, '-')}.${extension}`;
        audioFile = new File([audioBlob], fileName, { type: mimeType });
        duration = (Date.now() - AppState.recordingStartTime) / 1000;
        
        Logger.log(`Recording stopped. File: ${fileName}, Size: ${(audioFile.size / 1024).toFixed(2)} KB, Duration: ${duration.toFixed(1)}s`);

        AppState.isRecording = false;

        // Guardar el archivo en el estado
        AppState.currentAudioFile = audioFile;
        AppState.audioURL = URL.createObjectURL(audioFile);

        displayAudioPreview(audioFile, duration); // Mostrar el archivo en preview
        DOM.audioPreview.classList.remove('hidden'); // Mostrar la seccion de preview

        // Restaurar UI del boton
        restoreRecordButton();
        
        // Rehabilitar controles
        DOM.selectFileBtn.disabled = false;
        DOM.fileInput.disabled = false;

    } catch (error) {
        console.error('Error stopping recording:', error);
        showError('Error stopping recording: ' + error.message);
        AppState.isRecording = false;
        AppState.recordingType = null;
        
        // Limpiar el recorder
        if (AppState.audioRecorder) {
            AppState.audioRecorder.cleanup();
        }
        
        // Asegurar que el boton se restaure en caso de error
        restoreRecordButton();
        DOM.selectFileBtn.disabled = false;
        DOM.fileInput.disabled = false;
    }
}

/* Restaura el botón de grabación a su estado normal */
function restoreRecordButton() {
    DOM.recordBtn.classList.remove('recording');
    DOM.recordBtn.title = 'Record Audio';
    
    // Restaurar ícono de micrófono
    DOM.recordBtn.innerHTML = `
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/>
            <path d="M19 10v2a7 7 0 0 1-14 0v-2"/>
            <line x1="12" y1="19" x2="12" y2="23"/>
            <line x1="8" y1="23" x2="16" y2="23"/>
        </svg>
    `;

    // Rehabilitar otros controles
    DOM.selectFileBtn.disabled = false;
    DOM.fileInput.disabled = false;
    
    // Detener el timer si existe
    if (AppState.recordingTimer) {
        clearInterval(AppState.recordingTimer);
        AppState.recordingTimer = null;
    }
}

/* Actualiza el timer de grabación */
function updateRecordingTimer() {
    AppState.recordingTimer = setInterval(() => {
        const elapsed = Math.floor((Date.now() - AppState.recordingStartTime) / 1000);
        const minutes = Math.floor(elapsed / 60);
        const seconds = elapsed % 60;
        const timeStr = `${minutes}:${seconds.toString().padStart(2, '0')}`;
        
        // Actualizar el título del botón con el tiempo
        DOM.recordBtn.title = `Recording... ${timeStr}`;
    }, 1000);
}

/* Muestra el modal de seleccion de tipo de grabacion */
function showRecordTypeModal() {
    // Verificar compatibilidad del navegador
    const support = AudioRecorder.checkBrowserSupport();
    
    const compatibilityWarning = document.getElementById('compatibilityWarning');
    const compatibilityMessage = document.getElementById('compatibilityMessage');
    const optionSystem = document.getElementById('optionSystem');
    const optionBoth = document.getElementById('optionBoth');
    
    // Resetear estado
    compatibilityWarning.classList.add('hidden');
    optionSystem.classList.remove('disabled');
    optionBoth.classList.remove('disabled');
    
    // Verificar problemas de compatibilidad
    const issues = [];
    
    if (!support.isSecureContext) {
        issues.push('HTTPS required: System audio capture requires a secure connection. Please access via HTTPS.');
    }
    
    if (!support.getDisplayMedia) {
        issues.push('Browser not supported: Your browser does not support system audio capture. Please use Chrome or Microsoft Edge.');
    }
    
    if (!support.getUserMedia) {
        issues.push('Microphone access not supported: Your browser does not support microphone access.');
    }
    
    // Mostrar advertencias si hay problemas
    if (issues.length > 0) {
        compatibilityWarning.classList.remove('hidden');
        compatibilityMessage.innerHTML = '<strong>Compatibility Issues:</strong><br>' + issues.join('<br>');
        
        // Deshabilitar opciones no soportadas
        if (!support.getDisplayMedia || !support.isSecureContext) {
            optionSystem.classList.add('disabled');
            optionBoth.classList.add('disabled');
        }
    }
    
    DOM.recordTypeModal.classList.remove('hidden');
}

/* Cierra el modal de selección de tipo de grabación */
function closeRecordTypeModal() {
    DOM.recordTypeModal.classList.add('hidden');
}

/* Maneja el click en el botón de grabar */
function handleRecordButtonClick() {
    if (AppState.isRecording) {
        // Si está grabando, detener según el tipo
        stopRecording();
    } else {
        // Si no está grabando, mostrar modal de selección
        showRecordTypeModal();
    }
}

/* FUNCIONES DE GRABACIÓN DE AUDIO DEL SISTEMA */
/* Inicia la grabación de audio del sistema */
async function startSystemRecording() {
    try {
        // Si ya hay un archivo cargado, limpiar
        if (AppState.currentAudioFile) {
            clearCurrentAudio();
        }

        AppState.isRecordingSystem = true;
        AppState.systemRecordingStartTime = Date.now();

        // Actualizar UI del botón
        DOM.recordSystemBtn.classList.add('recording');
        DOM.recordSystemBtn.title = 'Click to stop recording';
        
        // Cambiar ícono a cuadrado de detener
        DOM.recordSystemBtn.innerHTML = `
            <svg viewBox="0 0 24 24" fill="currentColor">
                <rect x="6" y="6" width="12" height="12" rx="2" ry="2"/>
            </svg>
        `;
        
        // Deshabilitar otros controles durante la grabación
        DOM.selectFileBtn.disabled = true;
        DOM.fileInput.disabled = true;
        DOM.recordBtn.disabled = true;

        // Iniciar el contador de tiempo
        updateSystemRecordingTimer();

        // Iniciar grabación en el backend (no bloquea)
        const response = await fetch('/api/start-system-recording', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            }
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Failed to start system audio recording');
        }

        const data = await response.json();
        
        Logger.log('System audio recording started:', data);

    } catch (error) {
        console.error('Error starting system audio recording:', error);
        showError(error.message || 'Error starting system audio recording. Make sure your system supports audio loopback.');
        AppState.isRecordingSystem = false;
        
        // Restaurar el botón en caso de error
        restoreSystemRecordButton();
    }
}

/* Detiene la grabación de audio del sistema */
async function stopSystemRecording() {
    try {
        // Obtener el usuario actual para guardar el registro
        const user = JSON.parse(localStorage.getItem('user'));
        const userId = user ? user.id : null;
        
        // Llamar al endpoint para detener la grabación
        const response = await fetch('/api/stop-system-recording', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ user_id: userId })
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Failed to stop system audio recording');
        }

        const recordData = await response.json();

        // Restaurar UI INMEDIATAMENTE después de recibir la respuesta
        AppState.isRecordingSystem = false;
        restoreSystemRecordButton();

        const fileName = recordData.filename || `system_recording_${new Date().toISOString().replace(/[:.]/g, '-')}.flac`;
        const mimeType = recordData.filename?.endsWith('.flac') ? 'audio/flac' : 'audio/wav';
        const duration = recordData.duration || (Date.now() - AppState.systemRecordingStartTime) / 1000;

        // Si hay una URL de descarga (archivo en S3), usarla directamente para el preview
        if (recordData.download_url) {
            // Crear un File stub (sin datos reales) para mantener compatibilidad
            const audioFile = new File([], fileName, { type: mimeType });
            
            // Guardar la información completa del archivo remoto
            AppState.remoteAudioURL = recordData.download_url;
            AppState.audioURL = recordData.download_url;
            AppState.currentAudioFile = audioFile;
            AppState.remoteFileId = recordData.file_id; // Guardar el file_id correcto con el prefijo
            AppState.lastRecordingId = recordData.recording_id; // Guardar el recording_id para reutilizarlo
            
            // Mostrar preview usando la URL directa (sin descargar)
            displayAudioPreview(audioFile, duration, recordData.download_url);
            DOM.audioPreview.classList.remove('hidden');
            return; // Salir temprano - no necesitamos descargar el archivo
        }
        
        // Archivo local, necesitamos descargarlo
        const downloadUrl = `/uploads/${recordData.file_id}`;
        const fileResponse = await fetch(downloadUrl);
        
        if (!fileResponse.ok) {
            throw new Error(`Failed to download recording: ${fileResponse.status}`);
        }
        
        const blob = await fileResponse.blob();
        
        if (blob.size === 0) {
            throw new Error('Downloaded file is empty');
        }
        
        const audioFile = new File([blob], fileName, { type: mimeType });

        // Guardar el archivo en el estado
        AppState.currentAudioFile = audioFile;
        AppState.audioURL = URL.createObjectURL(audioFile);

        displayAudioPreview(audioFile, duration);
        DOM.audioPreview.classList.remove('hidden');

    } catch (error) {
        console.error('Error stopping system recording:', error);
        showError('Error stopping system audio recording: ' + error.message);
        AppState.isRecordingSystem = false;
        
        // Asegurar que el botón se restaure en caso de error
        restoreSystemRecordButton();
    }
}

/* Restaura el botón de grabación del sistema a su estado normal */
function restoreSystemRecordButton() {
    DOM.recordSystemBtn.classList.remove('recording');
    DOM.recordSystemBtn.title = 'Record System Audio (What\'s Playing)';
    
    // Restaurar ícono de música
    DOM.recordSystemBtn.innerHTML = `
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M9 18V5l12-2v13"></path>
            <circle cx="6" cy="18" r="3"></circle>
            <circle cx="18" cy="16" r="3"></circle>
        </svg>
    `;

    // Rehabilitar otros controles
    DOM.selectFileBtn.disabled = false;
    DOM.fileInput.disabled = false;
    DOM.recordBtn.disabled = false;
    
    // Detener el timer si existe
    if (AppState.systemRecordingTimer) {
        clearInterval(AppState.systemRecordingTimer);
        AppState.systemRecordingTimer = null;
    }
}

/* Actualiza el timer de grabación del sistema */
function updateSystemRecordingTimer() {
    AppState.systemRecordingTimer = setInterval(() => {
        const elapsed = Math.floor((Date.now() - AppState.systemRecordingStartTime) / 1000);
        const minutes = Math.floor(elapsed / 60);
        const seconds = elapsed % 60;
        const timeStr = `${minutes}:${seconds.toString().padStart(2, '0')}`;
        
        // Actualizar el título del botón con el tiempo transcurrido
        DOM.recordSystemBtn.title = `Recording... ${timeStr} - Click to stop`;
    }, 1000);
}

/* Maneja el click en el botón de grabar audio del sistema */
function handleSystemRecordButtonClick() {
    if (AppState.isRecordingSystem) {
        // Detener la grabación
        stopSystemRecording();
    } else {
        // Iniciar la grabación
        startSystemRecording();
    }
}

/* Procesa el audio/video (envía al backend) */
async function processAudio() {
    if (!AppState.currentAudioFile) {
        showError('No audio or video file selected.');
        return;
    }
    
    if (AppState.isProcessing) {
        return;
    }
    
    AppState.isProcessing = true;
    DOM.processBtn.disabled = true;
    DOM.processBtn.innerHTML = createSpinnerHTML('Processing...');
    
    try {
        // Obtener el usuario actual
        const user = JSON.parse(localStorage.getItem('user'));
        if (!user || !user.id) {
            throw new Error('User session not found. Please log in again.');
        }
        
        // Obtener el idioma seleccionado
        const selectedLanguage = DOM.languageSelect ? DOM.languageSelect.value : 'en';
        
        // Determinar si usar un agente
        const useAgent = AppState.selectedAgent !== null;
        const currentAgentId = useAgent ? AppState.selectedAgent.id : null;
        
        // DETECTAR ESTADO DEL ARCHIVO Y CONFIGURACIÓN
        const isSameFile = AppState.lastProcessedFile && 
                          AppState.lastProcessedFile === AppState.currentAudioFile.name;
        const hasTranscription = AppState.lastRecordingId && AppState.lastTranscription;
        const isSameLanguage = AppState.lastLanguage === selectedLanguage;
        const isSameAgent = AppState.lastAgentId === currentAgentId;
        const isDifferentAgent = !isSameAgent;
        
        // RESTRICCIÓN: Evitar procesamiento redundante
        if (isSameFile && hasTranscription && isSameLanguage && isSameAgent) {
            AppState.isProcessing = false;
            DOM.processBtn.disabled = false;
            const summarizeLabel = 'Summarize';
            DOM.processBtn.innerHTML = `
                <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                    <path d="M10 3V17M10 17L15 12M10 17L5 12" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
                </svg>
                <span>${summarizeLabel}</span>
            `;
            
            const agentName = useAgent ? AppState.selectedAgent.name : 'default configuration';
            const message = `This audio has already been processed with ${agentName} in ${selectedLanguage}. Please select a different agent or language to generate a new summary.`;
            showError(message);
            return;
        }
        
        const canReuseTranscription = isSameFile && hasTranscription && isSameLanguage && isDifferentAgent && useAgent;
        
        if (canReuseTranscription) {
            Logger.log('Reutilizando transcripcion existente, solo regenerando resumen con nuevo agente');
            
            // Mostrar mensaje de regeneración
            showLoadingSkeleton('Regenerating summary with new agent...');
            
            // Llamar al endpoint de regeneracion
            const regenerateData = {
                recording_id: AppState.lastRecordingId,
                agent_id: currentAgentId,
                requester_id: user.id
            };
            
            updateLoadingMessage(`Processing with ${AppState.selectedAgent.name}...`);
            
            const regenerateResponse = await apiFetch('/api/regenerate-summary', {
                method: 'POST',
                body: JSON.stringify(regenerateData)
            });
            
            if (!regenerateResponse.ok) {
                const error = await regenerateResponse.json();
                throw new Error(error.error || 'Failed to regenerate summary');
            }
            
            const result = await regenerateResponse.json();
            Logger.log('Summary regenerated:', result);
            
            // Actualizar el último agente usado
            AppState.lastAgentId = currentAgentId;
            
            // Ocultar skeleton loader
            hideLoadingSkeleton();
            
            // Mostrar el resultado (esto cargará todos los resúmenes disponibles)
            await displaySummary(result);
            
            // Habilitar el chat
            DOM.chatInput.disabled = false;
            DOM.sendChatBtn.disabled = false;
            
        } else {
        // Nombre final de la grabación (se usa en subida o renombrado previo)
        const apiBaseUrl = API_CONFIG.BASE_URL;
        let baseName = AppState.recordingBaseName || 'recording';
        if (DOM.recordingNameInput && DOM.recordingNameInput.value.trim()) {
            baseName = DOM.recordingNameInput.value.trim();
        }
        // Sanitizar: quitar caracteres peligrosos y puntos finales
        baseName = baseName.replace(/[\\/:*?"<>|]/g, '').replace(/\.+$/, '');
        if (!baseName) baseName = 'recording';
        const finalExt = AppState.recordingExt || guessExtFromMime(AppState.currentAudioFile.type) || '';
        AppState.recordingDisplayName = `${baseName}${finalExt}`;

        // PROCESO COMPLETO: Subir, transcribir y resumir
            Logger.log('Procesando archivo completo (subir + transcribir + resumir)');
            
            showLoadingSkeleton('Uploading audio file...');
            
            let fileId, recordingId;
            
            // CASO ESPECIAL: Si el archivo ya está en S3 (remoteAudioURL existe, size=0)
            // y tenemos recording_id, podemos omitir la subida y usar el archivo existente
            if (AppState.remoteAudioURL && AppState.currentAudioFile.size === 0 && AppState.lastRecordingId) {
                Logger.log('Archivo ya esta en S3, reutilizando recording_id:', AppState.lastRecordingId);
                // Usar el file_id correcto que guardamos cuando se subió a S3
                fileId = AppState.remoteFileId || AppState.currentAudioFile.name;
                recordingId = AppState.lastRecordingId;

            // Si el usuario cambio el nombre, renombrar antes de procesar
            try {
                const renameResponse = await apiFetch(`/api/recordings/${recordingId}/rename`, {
                    method: 'PUT',
                    body: JSON.stringify({
                        new_name: AppState.recordingDisplayName
                    })
                });
                if (!renameResponse.ok) {
                    const err = await renameResponse.json().catch(() => ({}));
                    console.warn('No se pudo renombrar antes de procesar:', err.error || renameResponse.statusText);
                }
            } catch (renameErr) {
                console.warn('Error renombrando grabacion antes de procesar (remoto):', renameErr);
            }

                updateLoadingMessage('Transcribing audio...');
            } else {
                // El archivo es local o necesita ser subido
                let fileToUpload = AppState.currentAudioFile;
                
                // Si es remoto pero NO tenemos recording_id, el archivo está en S3 pero perdimos la referencia
                // Esto puede pasar si se recarga la página. Mostrar mensaje más útil.
                if (AppState.remoteAudioURL && AppState.currentAudioFile.size === 0) {
                    throw new Error('The audio file preview has been lost. Please check your Recordings page to see if the file was saved, or record the audio again to process it.');
                }
                
                // Validar tamaño del archivo antes de subir (validación adicional)
                const maxSize = AppState.maxUploadBytes || (100 * 1024 * 1024);
                if (fileToUpload.size > maxSize) {
                    const limitMB = AppState.maxUploadMB || Math.round(maxSize / (1024 * 1024));
                    const fileSizeMB = (fileToUpload.size / (1024 * 1024)).toFixed(2);
                    throw new Error(`File is too large (${fileSizeMB}MB). Maximum size is ${limitMB}MB. Please select a smaller file.`);
                }
                
                // Subir el archivo
            const formData = new FormData();
            formData.append('audio', fileToUpload);
            formData.append('user_id', user.id);
                
                // Agregar team_id si está seleccionado
                const teamId = DOM.teamSelect ? DOM.teamSelect.value : '';
                if (teamId) {
                    formData.append('team_id', teamId);
                }
                
            // Nombre visible de la grabación (editable por el usuario, sin extensión)
            formData.append('display_name', AppState.recordingDisplayName);
                
                const uploadResponse = await fetch('/api/upload', {
                    method: 'POST',
                    body: formData
                });
                
                if (!uploadResponse.ok) {
                    const error = await safeJsonParse(uploadResponse);
                    // Mejorar mensaje de error para 413
                    if (uploadResponse.status === 413) {
                        const limitMB = AppState.maxUploadMB || 750;
                        const fileSizeMB = fileToUpload.size ? (fileToUpload.size / (1024 * 1024)).toFixed(2) : 'unknown';
                        throw new Error(`File is too large (${fileSizeMB}MB). Maximum size is ${limitMB}MB. Please select a smaller file.`);
                    }
                    throw new Error(error.error || 'Failed to upload file');
                }
                
                const uploadData = await safeJsonParse(uploadResponse);
                fileId = uploadData.file_id;
                recordingId = uploadData.recording_id;
            }
            
            Logger.log('File uploaded successfully:', fileId);
            
            // Cambiar mensaje: Transcribiendo
            updateLoadingMessage('Transcribing audio...');
            
            // Preparar participantes (incluir usuario actual automáticamente)
            const participantsData = [
                // Usuario actual siempre se incluye
                {
                    user_id: user.id,
                    is_internal: true
                },
                // Agregar otros participantes
                ...AppState.participants.map(p => ({
                    user_id: p.is_internal ? p.id : null,
                    participant_name: p.is_internal ? null : p.name,
                    is_internal: p.is_internal
                }))
            ];
            
            let processData;
            let endpoint;
            
            if (useAgent) {
                // Usar el endpoint de agentes
                endpoint = '/api/process-with-agent';
                processData = {
                    file_id: fileId,
                    recording_id: recordingId,
                    language: selectedLanguage,
                    agent_id: currentAgentId,
                    requester_id: user.id,
                    participants: participantsData
                };
                updateLoadingMessage(`Processing with ${AppState.selectedAgent.name}...`);
            } else {
                // Usar el endpoint estandar
                endpoint = '/api/process';
                processData = {
                    file_id: fileId,
                    recording_id: recordingId,
                    language: selectedLanguage,
                    participants: participantsData
                };
            }
            
            // Simular progreso con mensajes cambiantes
            const analyzingMessage = 'Analyzing dialogues...';
            const generatingMessage = 'Generating summary...';
            
            const messageTimeout1 = setTimeout(() => {
                updateLoadingMessage(analyzingMessage);
            }, 15000);
            
            const messageTimeout2 = setTimeout(() => {
                updateLoadingMessage(generatingMessage);
            }, 30000);
            
            const processResponse = await fetch(endpoint, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(processData)
            });
            
            // Limpiar timeouts
            clearTimeout(messageTimeout1);
            clearTimeout(messageTimeout2);
            
            if (!processResponse.ok) {
                const error = await safeJsonParse(processResponse);
                throw new Error(error.error || 'Failed to process audio');
            }
            
            // Último mensaje antes de mostrar resultado
            updateLoadingMessage('Finalizing summary...');
            await new Promise(resolve => setTimeout(resolve, 500));
            
            let result = await safeJsonParse(processResponse);
            
            // Si el backend responde 202, el procesamiento se ejecuta en background.
            // En ese caso, hacer polling hasta que exista transcripción y luego cargarla.
            if (processResponse.status === 202) {
                const effectiveRecordingId = result.recording_id || recordingId;
                if (!effectiveRecordingId) {
                    throw new Error('Processing started but recording_id was not returned.');
                }
                
                updateLoadingMessage('Processing in background... waiting for transcription...');
                
                const loaded = await waitForRecordingProcessing(effectiveRecordingId, user.id, {
                    maxWaitMs: 30 * 60 * 1000, // 30 minutos
                    intervalMs: 3000
                });
                
                // Normalizar formato para displaySummary()
                const transcriptionObj = loaded.transcription || {};
                
                // Verificar si es duplicado (los datos ya vienen de waitForRecordingProcessing)
                const loadedIsDuplicate = loaded.is_duplicate === true;
                const loadedOriginalId = loaded.original_recording_id || loaded.duplicate_recording_id;
                
                result = {
                    success: true,
                    is_duplicate: loadedIsDuplicate,
                    duplicate_recording_id: loadedIsDuplicate ? loadedOriginalId : null,
                    transcription: transcriptionObj.transcription_text || '',
                    dialogues: transcriptionObj.dialogues || [],
                    // Los resumenes se cargan desde BD en displaySummary(). No es necesario incluirlos aqui.
                };
                
                // Asegurar que AppState.lastRecordingId use el recording correcto
                // Si es duplicado, usar el original; si no, usar el actual
                if (loadedIsDuplicate && loadedOriginalId) {
                    recordingId = loadedOriginalId;
                    Logger.log(`Duplicate detected via polling. Using original recording: ${loadedOriginalId}`);
                } else {
                    recordingId = effectiveRecordingId;
                }
            }
            
            Logger.log('Processing completed:', result);
            
            // DETECTAR SI ES UN DUPLICADO
            const isDuplicate = result.is_duplicate === true;
            const effectiveRecordingId = isDuplicate ? result.duplicate_recording_id : recordingId;
            
            if (isDuplicate) {
                Logger.log('Duplicate meeting detected:', result.duplicate_recording_id);
            }
            
            // GUARDAR INFORMACION PARA REUTILIZACION
            AppState.lastProcessedFile = AppState.currentAudioFile.name;
            AppState.lastRecordingId = effectiveRecordingId;
            AppState.lastTranscription = result.transcription;
            AppState.lastDialogues = result.dialogues;
            AppState.lastLanguage = selectedLanguage;
            AppState.lastAgentId = currentAgentId;
            AppState.lastIsDuplicate = isDuplicate;
            
            // Ocultar skeleton loader
            hideLoadingSkeleton();
            
            // Mostrar el resultado (esto cargara todos los resumenes disponibles)
            await displaySummary(result);
            
            // Habilitar el chat
            DOM.chatInput.disabled = false;
            DOM.sendChatBtn.disabled = false;
            
            // Preparar datos para mapeo inline de speakers
            if (shouldShowSpeakerMapping(result.dialogues)) {
                try {
                    // Usar apiFetch para incluir autenticacion JWT
                    const participantsResponse = await apiFetch(
                        `/api/recordings/${effectiveRecordingId}/participants`
                    );
                    const participantsData = await participantsResponse.json();
                    if (participantsData.success && participantsData.participants) {
                        // Guardar participantes para el mapeo inline
                        AppState.speakerMappingData.participants = participantsData.participants;
                        AppState.speakerMappingData.recordingId = effectiveRecordingId;
                        AppState.localSpeakerMapping = {};
                        
                        // Re-renderizar la transcripcion con el panel de mapeo
                        refreshTranscriptionWithMappingPanel();
                    }
                } catch (err) {
                    console.warn('Could not load participants for speaker mapping:', err);
                }
            }
        }
        
    } catch (error) {
        console.error('Error processing audio:', error);
        
        // Ocultar skeleton loader en caso de error
        hideLoadingSkeleton();
        
        // Mostrar placeholder de nuevo
        renderSummaryPlaceholder();
        
        showError('Error: ' + error.message);
    } finally {
        AppState.isProcessing = false;
        DOM.processBtn.disabled = false;
        const summarizeLabel = 'Summarize';
        DOM.processBtn.innerHTML = `
            <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                <path d="M10 3V17M10 17L15 12M10 17L5 12" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
            </svg>
            <span>${summarizeLabel}</span>
        `;
    }
}

/**
 * Limpia un recording que fue marcado como duplicado.
 * Se ejecuta en segundo plano despues de que el frontend procese los datos del original.
 * @param {number} recordingId - ID del recording duplicado a eliminar
 * @param {number} requesterId - ID del usuario que hace la solicitud
 * @returns {Promise<object>} - Resultado de la operacion
 */
async function cleanupDuplicateRecording(recordingId, requesterId) {
    try {
        const response = await apiFetch(
            `/api/recordings/${recordingId}/cleanup-duplicate?requester_id=${requesterId}`,
            { method: 'DELETE' }
        );
        
        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            console.warn('Cleanup duplicate failed:', errorData.error || response.statusText);
            return { success: false, error: errorData.error };
        }
        
        const result = await response.json();
        Logger.log('Duplicate recording cleaned up:', result);
        return result;
    } catch (err) {
        console.warn('Error cleaning up duplicate recording:', err);
        return { success: false, error: err.message };
    }
}

async function waitForRecordingProcessing(recordingId, requesterId, options = {}) {
    const {
        maxWaitMs = 15 * 60 * 1000,
        intervalMs = 3000
    } = options;
    
    const start = Date.now();
    
    while (Date.now() - start < maxWaitMs) {
        // 1) Consultar status (rápido)
        const statusResp = await apiFetch(`/api/recordings/${recordingId}/status?requester_id=${requesterId}`, {
            method: 'GET',
            timeout: 30000
        });
        const statusData = await statusResp.json().catch(() => ({}));
        
        if (!statusResp.ok) {
            throw new Error(statusData.error || `Failed to check processing status (HTTP ${statusResp.status})`);
        }
        
        if (statusData.status === 'failed_processing') {
            throw new Error('Processing failed. Please check server logs and try again.');
        }
        
        // 2) Detectar si es un duplicado - usar datos del recording ORIGINAL
        if (statusData.is_duplicate && statusData.original_recording_id) {
            Logger.log(`Duplicate detected! Original recording: ${statusData.original_recording_id}`);
            
            // Actualizar el estado para indicar que es duplicado
            AppState.lastIsDuplicate = true;
            AppState.lastRecordingId = statusData.original_recording_id; // Usar el original
            
            // El endpoint /status ya devuelve los datos del original cuando es duplicado
            // Usar esos datos directamente si estan disponibles
            let contentData;
            
            if (statusData.transcription && statusData.summaries) {
                // Los datos ya vienen del endpoint status
                // Normalizar: transcription puede ser objeto o string
                const transcriptionObj = statusData.transcription;
                const transcriptionText = typeof transcriptionObj === 'object' 
                    ? transcriptionObj.transcription_text || '' 
                    : transcriptionObj || '';
                const dialogues = typeof transcriptionObj === 'object' 
                    ? transcriptionObj.dialogues || [] 
                    : [];
                
                contentData = {
                    success: true,
                    transcription: {
                        transcription_text: transcriptionText,
                        dialogues: dialogues
                    },
                    summaries: statusData.summaries,
                    participants: statusData.participants || [],
                    is_duplicate: true,
                    duplicate_recording_id: statusData.original_recording_id,
                    original_recording_id: statusData.original_recording_id,
                    original_recording: statusData.original_recording
                };
            } else {
                // Fallback: cargar datos del recording ORIGINAL
                const contentResp = await apiFetch(`/api/recordings/${statusData.original_recording_id}/summaries?requester_id=${requesterId}`, {
                    method: 'GET',
                    timeout: 30000
                });
                contentData = await contentResp.json().catch(() => ({}));
                if (!contentResp.ok) {
                    throw new Error(contentData.error || `Failed to load original recording data (HTTP ${contentResp.status})`);
                }
                
                // Marcar como duplicado en los datos retornados
                contentData.is_duplicate = true;
                contentData.duplicate_recording_id = statusData.original_recording_id;
                contentData.original_recording_id = statusData.original_recording_id;
            }
            
            // Limpiar el recording duplicado en segundo plano (no bloquear UI)
            cleanupDuplicateRecording(recordingId, requesterId).catch(err => {
                console.warn('Could not cleanup duplicate recording:', err);
            });
            
            return contentData;
        }
        
        // 3) Cuando esté procesado (o ya exista transcripción), cargar contenido
        if (statusData.status === 'processed' || statusData.has_transcription) {
            const contentResp = await apiFetch(`/api/recordings/${recordingId}/summaries?requester_id=${requesterId}`, {
                method: 'GET',
                timeout: 30000
            });
            const contentData = await contentResp.json().catch(() => ({}));
            if (!contentResp.ok) {
                throw new Error(contentData.error || `Failed to load transcription (HTTP ${contentResp.status})`);
            }
            // Puede que aún no esté la transcripción aunque status diga processed (condición de carrera),
            // por eso validamos y si falta seguimos esperando un poco.
            if (contentData.transcription && contentData.transcription.transcription_text) {
                return contentData;
            }
        }
        
        await new Promise(resolve => setTimeout(resolve, intervalMs));
    }
    
    throw new Error('Processing is taking too long. Please try again later or check server status.');
}

/* EVENT LISTENERS */
/* Inicializa todos los event listeners */
function initializeEventListeners() {
    // Sidebar events
    if (DOM.sidebarToggleBtn) {
        DOM.sidebarToggleBtn.addEventListener('click', toggleSidebar);
    }
    
    if (DOM.sidebarOverlay) {
        DOM.sidebarOverlay.addEventListener('click', closeSidebar);
    }
    
    // Botón de grabación (solo existe en index.html)
    if (DOM.recordBtn) {
        DOM.recordBtn.addEventListener('click', handleRecordButtonClick);
    }
    
    // Modal de selección de tipo de grabación (solo existe en index.html)
    if (DOM.closeRecordTypeModalBtn) {
        DOM.closeRecordTypeModalBtn.addEventListener('click', closeRecordTypeModal);
    }
    
    if (DOM.recordTypeModal) {
        // Cerrar modal al hacer click fuera
        DOM.recordTypeModal.addEventListener('click', (e) => {
            if (e.target === DOM.recordTypeModal) {
                closeRecordTypeModal();
            }
        });
    }
    
    // Manejar selección de tipo de grabación (solo existe en index.html)
    document.querySelectorAll('.record-type-option').forEach(button => {
        button.addEventListener('click', () => {
            const type = button.getAttribute('data-type');
            closeRecordTypeModal();
            startRecording(type);
        });
    });
    
    // Click en el botón de seleccionar archivo (solo existe en index.html)
    if (DOM.selectFileBtn) {
        DOM.selectFileBtn.addEventListener('click', () => {
            DOM.fileInput.click();
        });
    }
    
    // Cambio en el input de archivo (solo existe en index.html)
    if (DOM.fileInput) {
        DOM.fileInput.addEventListener('change', (e) => {
            const file = e.target.files[0];
            if (file) {
                handleAudioFile(file);
            }
        });
    }
    
    // Cambio en el selector de agentes (solo existe en index.html)
    if (DOM.agentSelect) {
        DOM.agentSelect.addEventListener('change', updateAgentDescription);
    }
    
    // Drag and Drop en el upload box (solo existe en index.html)
    if (DOM.uploadBox) {
        DOM.uploadBox.addEventListener('dragover', (e) => {
            e.preventDefault();
            DOM.uploadBox.classList.add('drag-over');
        });
        
        DOM.uploadBox.addEventListener('dragleave', () => {
            DOM.uploadBox.classList.remove('drag-over');
        });
        
        DOM.uploadBox.addEventListener('drop', (e) => {
            e.preventDefault();
            DOM.uploadBox.classList.remove('drag-over');
            
            const file = e.dataTransfer.files[0];
            if (file) {
                handleAudioFile(file);
            }
        });
    }
    
    // Botón de procesar (solo existe en index.html)
    if (DOM.processBtn) {
        DOM.processBtn.addEventListener('click', processAudio);
    }
    
    // Botón de eliminar audio (solo existe en index.html)
    if (DOM.removeAudioBtn) {
        DOM.removeAudioBtn.addEventListener('click', clearCurrentAudio);
    }
    
    // Modales de error (común a todas las páginas)
    if (DOM.closeModalBtn) {
        DOM.closeModalBtn.addEventListener('click', closeErrorModal);
    }
    
    if (DOM.closeErrorBtn) {
        DOM.closeErrorBtn.addEventListener('click', closeErrorModal);
    }
    
    if (DOM.errorModal) {
        // Click fuera del modal para cerrar
        DOM.errorModal.addEventListener('click', (e) => {
            if (e.target === DOM.errorModal) {
                closeErrorModal();
            }
        });
    }
    
    // Chat (solo existe en index.html)
    if (DOM.sendChatBtn) {
        DOM.sendChatBtn.addEventListener('click', handleChatMessage);
    }
    
    if (DOM.chatInput) {
        DOM.chatInput.addEventListener('keypress', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleChatMessage();
            }
        });
    }
    
    // User Menu (común a todas las páginas - pero puede no existir en todas)
    if (DOM.btnUserMenu) {
        DOM.btnUserMenu.addEventListener('click', toggleUserMenu);
    }
    
    if (DOM.btnLogout) {
        DOM.btnLogout.addEventListener('click', logout);
    }
    
    if (DOM.btnChangePassword) {
        DOM.btnChangePassword.addEventListener('click', openChangePasswordModal);
    }
    
    // Change Password Modal (común a todas las páginas - pero puede no existir en todas)
    if (DOM.closeChangePasswordModalBtn) {
        DOM.closeChangePasswordModalBtn.addEventListener('click', closeChangePasswordModal);
    }
    
    if (DOM.cancelChangePasswordBtn) {
        DOM.cancelChangePasswordBtn.addEventListener('click', closeChangePasswordModal);
    }
    
    if (DOM.submitChangePasswordBtn) {
        DOM.submitChangePasswordBtn.addEventListener('click', handleChangePassword);
    }
    
    if (DOM.changePasswordModal) {
        // Cerrar modal al hacer click fuera
        DOM.changePasswordModal.addEventListener('click', (e) => {
            if (e.target === DOM.changePasswordModal) {
                closeChangePasswordModal();
            }
        });
    }
    
    // Toggle de visibilidad de contraseñas en el modal de cambio de contraseña
    document.querySelectorAll('.btn-toggle-password').forEach(btn => {
        btn.addEventListener('click', function() {
            const targetId = this.getAttribute('data-target');
            const input = document.getElementById(targetId);
            const iconHide = this.querySelector('.icon-hide');
            const iconShow = this.querySelector('.icon-show');
            
            if (input.type === 'password') {
                input.type = 'text';
                iconHide.classList.add('hidden');
                iconShow.classList.remove('hidden');
                this.title = 'Hide password';
            } else {
                input.type = 'password';
                iconHide.classList.remove('hidden');
                iconShow.classList.add('hidden');
                this.title = 'Show password';
            }
        });
    });
    
    // Participantes - Input y busqueda
    if (DOM.participantsInput) {
        DOM.participantsInput.addEventListener('input', handleParticipantsInput);
        DOM.participantsInput.addEventListener('keydown', handleParticipantsKeyDown);
        
        // Mostrar dropdown al hacer focus si no hay texto
        DOM.participantsInput.addEventListener('focus', () => {
            if (!DOM.participantsInput.value.trim()) {
                showAllAvailableUsers();
            }
        });
        
        // Cerrar sugerencias al perder el foco (con pequeno delay para permitir clicks en sugerencias)
        DOM.participantsInput.addEventListener('blur', () => {
            setTimeout(() => {
                hideParticipantSuggestions();
            }, 200);
        });
    }
    
    // Team Select - Actualizar participantes disponibles cuando cambie el equipo
    if (DOM.teamSelect) {
        DOM.teamSelect.addEventListener('change', handleTeamChange);
    }
    
    // Participants Dropdown Button - Mostrar todos los usuarios del equipo
    if (DOM.participantsDropdownBtn) {
        DOM.participantsDropdownBtn.addEventListener('click', handleParticipantsDropdownClick);
    }
    
    // Cerrar sugerencias al hacer click fuera
    document.addEventListener('click', (e) => {
        if (DOM.participantsSuggestions && 
            !e.target.closest('.participants-input-wrapper') && 
            !e.target.closest('.participants-suggestions')) {
            hideParticipantSuggestions();
        }
    });
    
    // Cerrar el menú de usuario al hacer click fuera
    document.addEventListener('click', (e) => {
        if (!DOM.userDropdown) {
            return;
        }
        if (!DOM.userDropdown.classList.contains('hidden')) {
            if (!e.target.closest('.user-menu-section')) {
                closeUserMenu();
            }
        }
    });
}

/* Formatea la transcripcion con identificacion visual de hablantes */
function formatTranscriptionWithSpeakers(result, speakerMapping = null, enableInlineMapping = false) {
    if (!result.dialogues || result.dialogues.length === 0) {
        // Fallback al formato antiguo si no hay dialogos estructurados
        return result.transcription ? result.transcription.replace(/\n/g, '<br>') : 'No transcription available';
    }
    
    // Color uniforme para todos los hablantes
    const borderColor = '#08324A';
    
    // Obtener participantes para los dropdowns inline
    const participants = AppState.speakerMappingData.participants || [];
    const recordingId = AppState.speakerMappingData.recordingId || AppState.lastRecordingId;
    const canEditSpeakers = enableInlineMapping && participants.length > 0;
    
    let html = '<div class="dialogues-container">';
    
    result.dialogues.forEach((dialogue, index) => {
        const originalSpeaker = dialogue.original_speaker || dialogue.speaker;
        // Usar speaker_name si existe (del backend) o buscar en el mapping local
        let speakerName = dialogue.speaker_name;
        
        if (!speakerName && speakerMapping && speakerMapping[originalSpeaker]) {
            speakerName = speakerMapping[originalSpeaker];
        }
        
        // Tambien buscar en el estado local de mapeo
        if (!speakerName && AppState.localSpeakerMapping && AppState.localSpeakerMapping[originalSpeaker]) {
            speakerName = AppState.localSpeakerMapping[originalSpeaker];
        }
        
        const displayName = speakerName || `Speaker ${originalSpeaker}`;
        const hasMapping = speakerName && speakerName !== `Speaker ${originalSpeaker}`;
        
        // Generar dropdown o texto segun permisos y participantes disponibles
        let speakerDisplayHTML = '';
        if (canEditSpeakers) {
            // Encontrar el participante asignado a este speaker
            const assignedParticipant = participants.find(p => p.speaker_label === originalSpeaker);
            const selectedParticipantId = assignedParticipant ? (assignedParticipant.id || assignedParticipant.user_id) : '';
            
            speakerDisplayHTML = `
                <div class="dialogue-speaker-name dialogue-speaker-editable" data-speaker-label="${originalSpeaker}" style="display: flex; align-items: center; gap: 0.5rem;">
                    <svg class="speaker-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                        <circle cx="12" cy="7" r="4"></circle>
                    </svg>
                    <span style="font-weight: 600; color: var(--primary-color); min-width: 30px;">${originalSpeaker}:</span>
                    <select 
                        class="main-inline-speaker-select"
                        data-speaker="${originalSpeaker}"
                        data-recording-id="${recordingId}"
                        onchange="handleMainInlineSpeakerChange(this)"
                        style="padding: 0.25rem 0.5rem; font-size: 0.8rem; border: 1px solid var(--border-color); border-radius: 4px; background: var(--bg-color); cursor: pointer; min-width: 150px;">
                        <option value="">-- Select --</option>
                        ${participants.map(p => {
                            const pId = p.id || p.user_id;
                            const pName = p.name || `${p.first_name || ''} ${p.last_name || ''}`.trim();
                            const pType = p.is_internal ? '' : ' (External)';
                            const isSelected = pId == selectedParticipantId ? 'selected' : '';
                            const isDisabled = p.speaker_label && p.speaker_label !== originalSpeaker ? 'disabled' : '';
                            const assignedTo = p.speaker_label && p.speaker_label !== originalSpeaker ? ` (${p.speaker_label})` : '';
                            return `<option value="${pId}" ${isSelected} ${isDisabled}>${pName}${pType}${assignedTo}</option>`;
                        }).join('')}
                    </select>
                </div>
            `;
        } else {
            // Solo mostrar texto si no puede editar
            speakerDisplayHTML = `
                <div class="dialogue-speaker-name ${hasMapping ? '' : 'dialogue-speaker-unknown'}" data-speaker-label="${originalSpeaker}">
                    <svg class="speaker-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                        <circle cx="12" cy="7" r="4"></circle>
                    </svg>
                    <span class="speaker-display-name">${displayName}</span>
                </div>
            `;
        }
        
        html += `
            <div class="dialogue-block" data-speaker="${originalSpeaker}">
                ${speakerDisplayHTML}
                <div class="speaker-text" style="border-left: 4px solid ${borderColor};">
                    ${dialogue.text}
                </div>
            </div>
        `;
    });
    
    html += '</div>';
    return html;
}

/* Manejar cambio en dropdown inline de speaker en index (guarda inmediatamente) */
async function handleMainInlineSpeakerChange(selectElement) {
    const speaker = selectElement.dataset.speaker;
    const participantId = selectElement.value;
    const recordingId = parseInt(selectElement.dataset.recordingId);
    
    if (!recordingId || !speaker) return;
    
    // Deshabilitar el select mientras se guarda
    selectElement.disabled = true;
    const originalBorder = selectElement.style.border;
    selectElement.style.border = '1px solid #fbbf24';
    
    const participants = AppState.speakerMappingData.participants || [];
    
    try {
        if (participantId) {
            // Guardar el mapeo usando apiFetch para incluir autenticacion JWT
            const response = await apiFetch(`/api/recordings/${recordingId}/speaker-mappings`, {
                method: 'PUT',
                body: JSON.stringify({
                    mappings: [{
                        participant_id: parseInt(participantId),
                        speaker_label: speaker
                    }],
                    reindex: true
                })
            });
            
            if (!response.ok) {
                const error = await response.json();
                throw new Error(error.error || 'Failed to save speaker mapping');
            }
            
            const data = await response.json();
            
            if (data.success) {
                // Indicar exito visualmente
                selectElement.style.border = '1px solid #15803d';
                
                // Actualizar el participante en el cache local
                const participant = participants.find(p => (p.id || p.user_id) == participantId);
                if (participant) {
                    // Limpiar speaker_label de otros participantes que tenian este speaker
                    participants.forEach(p => {
                        if (p.speaker_label === speaker && (p.id || p.user_id) != participantId) {
                            p.speaker_label = null;
                        }
                    });
                    participant.speaker_label = speaker;
                    
                    // Actualizar mapeo local
                    const name = participant.name || `${participant.first_name || ''} ${participant.last_name || ''}`.trim();
                    if (!AppState.localSpeakerMapping) AppState.localSpeakerMapping = {};
                    AppState.localSpeakerMapping[speaker] = name;
                }
                
                // Actualizar todos los dropdowns del mismo speaker
                document.querySelectorAll(`.main-inline-speaker-select[data-speaker="${speaker}"]`).forEach(sel => {
                    if (sel !== selectElement) {
                        sel.value = participantId;
                    }
                });
                
                // Actualizar opciones en otros speakers para mostrar que este participante ya esta asignado
                document.querySelectorAll('.main-inline-speaker-select').forEach(sel => {
                    if (sel.dataset.speaker !== speaker) {
                        const option = sel.querySelector(`option[value="${participantId}"]`);
                        if (option && !option.disabled) {
                            const participantName = option.text.split(' (')[0];
                            option.disabled = true;
                            option.text = `${participantName} (${speaker})`;
                        }
                    }
                });
                
                setTimeout(() => {
                    selectElement.style.border = originalBorder;
                }, 1500);
            } else {
                throw new Error(data.error || 'Failed to save speaker mapping');
            }
        } else {
            // Para limpiar un mapeo, necesitamos encontrar el participante que tenia este speaker
            const previousParticipant = participants.find(p => p.speaker_label === speaker);
            
            if (previousParticipant) {
                // Usar apiFetch para incluir autenticacion JWT
                const response = await apiFetch(`/api/recordings/${recordingId}/speaker-mappings`, {
                    method: 'PUT',
                    body: JSON.stringify({
                        mappings: [{
                            participant_id: previousParticipant.id || previousParticipant.user_id,
                            speaker_label: null
                        }],
                        reindex: true
                    })
                });
                
                if (response.ok) {
                    selectElement.style.border = '1px solid #15803d';
                    
                    // Actualizar el cache local
                    previousParticipant.speaker_label = null;
                    if (AppState.localSpeakerMapping) {
                        delete AppState.localSpeakerMapping[speaker];
                    }
                    
                    // Actualizar todos los dropdowns del mismo speaker
                    document.querySelectorAll(`.main-inline-speaker-select[data-speaker="${speaker}"]`).forEach(sel => {
                        if (sel !== selectElement) {
                            sel.value = '';
                        }
                    });
                    
                    // Rehabilitar la opcion del participante en otros dropdowns
                    const prevId = previousParticipant.id || previousParticipant.user_id;
                    document.querySelectorAll('.main-inline-speaker-select').forEach(sel => {
                        const option = sel.querySelector(`option[value="${prevId}"]`);
                        if (option && option.disabled) {
                            const participantName = option.text.split(' (')[0];
                            option.disabled = false;
                            option.text = participantName;
                        }
                    });
                    
                    setTimeout(() => {
                        selectElement.style.border = originalBorder;
                    }, 1500);
                }
            } else {
                // No habia mapeo previo, solo resetear visualmente
                selectElement.style.border = originalBorder;
            }
        }
    } catch (error) {
        console.error('Error saving speaker mapping:', error);
        selectElement.style.border = '1px solid #ef4444';
        showError('Failed to save speaker assignment: ' + error.message);
        setTimeout(() => {
            selectElement.style.border = originalBorder;
        }, 2000);
    } finally {
        selectElement.disabled = false;
    }
}

/* Re-renderiza la transcripcion con el panel de mapeo */
function refreshTranscriptionWithMappingPanel() {
    // Buscar el tab de transcripcion (puede ser transcriptionTab o transcription-tab)
    let transcriptionTab = document.getElementById('transcriptionTab');
    if (!transcriptionTab) {
        transcriptionTab = document.getElementById('transcription-tab');
    }
    if (!transcriptionTab) {
        Logger.log('refreshTranscriptionWithMappingPanel: transcription tab not found');
        return;
    }
    
    // Buscar el contenedor de texto dentro del tab (debe ser .transcription-text)
    let transcriptionText = transcriptionTab.querySelector('.transcription-text');
    if (!transcriptionText) {
        // Si no existe .transcription-text, buscar .transcription-container y crear .transcription-text dentro
        const transcriptionContainer = transcriptionTab.querySelector('.transcription-container');
        if (transcriptionContainer) {
            transcriptionText = document.createElement('div');
            transcriptionText.className = 'transcription-text';
            transcriptionContainer.innerHTML = '';
            transcriptionContainer.appendChild(transcriptionText);
        } else {
            Logger.log('refreshTranscriptionWithMappingPanel: no container found');
            return;
        }
    }
    
    // Verificar que haya datos para renderizar
    if (!AppState.lastDialogues || AppState.lastDialogues.length === 0) {
        Logger.log('refreshTranscriptionWithMappingPanel: no dialogues to render');
        return;
    }
    
    // Verificar que haya participantes cargados
    if (!AppState.speakerMappingData.participants || AppState.speakerMappingData.participants.length === 0) {
        Logger.log('refreshTranscriptionWithMappingPanel: no participants loaded');
        return;
    }
    
    // Re-renderizar con el panel de mapeo habilitado
    const result = {
        dialogues: AppState.lastDialogues,
        transcription: AppState.lastTranscription
    };
    
    Logger.log('refreshTranscriptionWithMappingPanel: rendering with', AppState.speakerMappingData.participants.length, 'participants');
    transcriptionText.innerHTML = formatTranscriptionWithSpeakers(result, null, true);
}

/* Carga todos los resumenes disponibles para un recording */
async function loadAvailableSummaries(recordingId) {
    try {
        const user = JSON.parse(localStorage.getItem('user'));
        if (!user || !recordingId) {
            return [];
        }
        
        const response = await apiFetch(
            `/api/recordings/${recordingId}/summaries?requester_id=${user.id}`
        );
        
        if (!response.ok) {
            console.warn('Could not load available summaries');
            return [];
        }
        
        const data = await response.json();
        
        if (data.success && data.summaries) {
            return data.summaries;
        }
        
        return [];
    } catch (error) {
        console.error('Error loading available summaries:', error);
        return [];
    }
}

/* Muestra el resumen en la UI */
async function displaySummary(result) {
    // Ocultar el skeleton loader si está visible
    hideLoadingSkeleton();
    
    // Ocultar el placeholder
    if (DOM.summaryPlaceholder) {
        DOM.summaryPlaceholder.style.display = 'none';
    }
    
    // Limpiar contenedor previo
    DOM.summaryViewer.innerHTML = '';
    
    AppState.lastResult = result; // Guardar el resultado en el estado global (incluye transcripción para el chat)
    
    const transcriptionTabLabel = 'Transcription';
    
    // Cargar TODOS los resúmenes disponibles para este recording
    let allSummaries = [];
    if (AppState.lastRecordingId) {
        allSummaries = await loadAvailableSummaries(AppState.lastRecordingId);
        AppState.availableSummaries = allSummaries;
    }
    
    // Si no hay resúmenes en BD pero sí en el resultado actual, usar el resultado
    if (allSummaries.length === 0 && (result.agent_summary || result.speechmatics_summary)) {
        const tempSummary = {
            summary: result.agent_summary || result.speechmatics_summary?.content,
            agent_name: result.agent_used?.name || 'Default Summary',
            agent_id: result.agent_used?.id || null,
            provider: result.agent_used?.provider || 'speechmatics',
            summary_type: result.agent_summary ? 'agent' : 'speechmatics'
        };
        allSummaries = [tempSummary];
    }
    
    // Crear estructura de pestañas DINÁMICAS basadas en resúmenes disponibles
    const tabsContainer = document.createElement('div');
    tabsContainer.className = 'content-tabs';
    
    // Generar tabs para cada resumen
    let summaryTabsHTML = '';
    let summaryPanelsHTML = '';
    
    if (allSummaries.length > 0) {
        allSummaries.forEach((summary, index) => {
            const isActive = index === allSummaries.length - 1; // El más reciente activo
            const agentName = summary.agent_name || 'Default Summary';
            const provider = summary.provider || '';
            const summaryId = summary.id || `summary-${index}`;
            
            // Tab button
            summaryTabsHTML += `
                <button class="tab-btn ${isActive ? 'active' : ''}" data-tab="summary-${summaryId}">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M12 2L2 7l10 5 10-5-10-5z"></path>
                        <path d="M2 17l10 5 10-5"></path>
                        <path d="M2 12l10 5 10-5"></path>
                    </svg>
                    <span class="tab-agent-name">${agentName}</span>
                    ${provider ? `<span class="tab-provider-badge">${provider.toUpperCase()}</span>` : ''}
                </button>
            `;
            
            // Tab panel content
            const content = markdownToHtml(summary.summary);
            // Create download button for this summary - use recording_id, not summary.id
            // The API endpoint expects recording_id, not summary_id
            const recordingId = AppState.lastRecordingId;
            const downloadBtn = recordingId ? createDownloadButton('summary', recordingId) : createDownloadButton('summary', null, summary.summary);
            
            summaryPanelsHTML += `
                <div class="tab-panel ${isActive ? 'active' : ''}" id="summary-${summaryId}">
                    <div class="summary-container">
                        <div class="summary-section agent-summary-section">
                            <div class="summary-agent-header">
                                <div class="summary-agent-info">
                                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <path d="M12 2L2 7l10 5 10-5-10-5z"></path>
                                        <path d="M2 17l10 5 10-5"></path>
                                        <path d="M2 12l10 5 10-5"></path>
                                    </svg>
                                    <span class="agent-name">${agentName}</span>
                                    ${provider ? `<span class="provider-badge provider-${provider.toLowerCase()}">${provider.toUpperCase()}</span>` : ''}
                                </div>
                                <div class="summary-actions">
                                    ${downloadBtn}
                                </div>
                            </div>
                            <div class="speechmatics-summary-content">
                                ${content}
                            </div>
                        </div>
                    </div>
                </div>
            `;
        });
    }
    
    // Create download button for transcription - use recording_id
    // The API endpoint expects recording_id, not transcription_id
    const recordingIdForTranscription = AppState.lastRecordingId;
    const transcriptionDownloadBtn = recordingIdForTranscription ? 
        createDownloadButton('transcription', recordingIdForTranscription) : 
        createDownloadButton('transcription', null, result.transcription || '');
    
    tabsContainer.innerHTML = `
        <div class="tabs-navigation">
            <button class="tab-btn" data-tab="transcription">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M9 12h6M9 16h6M17 21H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/>
                </svg>
                ${transcriptionTabLabel}
            </button>
            ${summaryTabsHTML}
        </div>
        <div class="tabs-content">
            <div class="tab-panel" id="transcriptionTab">
                <div class="transcription-header">
                    <h4>Full Transcription</h4>
                    <div class="transcription-actions">
                        ${transcriptionDownloadBtn}
                    </div>
                </div>
                <div class="transcription-container">
                    <div class="transcription-text">
                        ${formatTranscriptionWithSpeakers(result)}
                    </div>
                </div>
            </div>
            ${summaryPanelsHTML}
        </div>
    `;
    
    DOM.summaryViewer.appendChild(tabsContainer);
    
    // Initialize download button event listeners
    initializeDownloadButtons(tabsContainer);
    
    // Agregar event listeners para las pestañas
    const tabButtons = tabsContainer.querySelectorAll('.tab-btn');
    const tabPanels = tabsContainer.querySelectorAll('.tab-panel');
    
    tabButtons.forEach(button => {
        button.addEventListener('click', () => {
            const targetTabId = button.getAttribute('data-tab');
            
            // Remover clase active de todos los botones y paneles
            tabButtons.forEach(btn => btn.classList.remove('active'));
            tabPanels.forEach(panel => panel.classList.remove('active'));
            
            // Agregar clase active al botón clickeado
            button.classList.add('active');
            
            // Mostrar el panel correspondiente usando el ID exacto
            const targetPanel = targetTabId === 'transcription' ? 
                document.getElementById('transcriptionTab') : 
                document.getElementById(targetTabId);
            
            if (targetPanel) {
                targetPanel.classList.add('active');
            } else {
                console.error('Panel not found for tab:', targetTabId);
            }
        });
    });
}

/* Detecta si el mensaje del usuario es una instrucción de edición del resumen */
function isEditInstruction(message) {
    const editKeywords = [
        // Palabras relacionadas con edición y cambios
        'edit', 'change', 'modify', 'update', 'rewrite', 'revise', 'improve',
        'edita', 'cambia', 'modifica', 'actualiza', 'reescribe', 'revisa', 'mejora',
        
        // Palabras relacionadas con formato y longitud
        'shorter', 'longer', 'brief', 'detailed', 'summarize', 'expand',
        'más corto', 'más largo', 'breve', 'detallado', 'resume', 'resumir', 'amplía', 'ampliar',
        
        // Palabras relacionadas con estructura
        'bullet', 'points', 'list', 'organize', 'structure', 'format',
        'viñetas', 'puntos', 'lista', 'organiza', 'organizar', 'estructura', 'formato',
        
        // Instrucciones directas
        'make it', 'hazlo', 'haz que', 'conviértelo', 'ponlo',
        
        // Referencias al resumen
        'the summary', 'this summary', 'el resumen', 'este resumen',
        
        // Instrucciones de transformación
        'translate', 'traduce', 'traducir', 'in spanish', 'in english', 'en español', 'en inglés',
        'highlight', 'focus on', 'emphasize', 'destaca', 'enfócate', 'enfatiza',
        'remove', 'add', 'include', 'exclude', 'elimina', 'agrega', 'añade', 'incluye', 'excluye',
        
        // Instrucciones de contenido específico
        'extract', 'extrae', 'show only', 'muestra solo', 'only show',
        'action items', 'decisions', 'next steps', 'tareas', 'decisiones', 'próximos pasos'
    ];
    
    const lowerMessage = message.toLowerCase();
    
    // Verificar si contiene alguna palabra clave de edición
    return editKeywords.some(keyword => lowerMessage.includes(keyword));
}

/* Obtiene el resumen actual de la UI */
function getCurrentSummary() {
    const summarySection = document.querySelector('.speechmatics-summary-content');
    if (summarySection) {
        return summarySection.textContent || summarySection.innerText;
    }
    // Si no hay resumen de Speechmatics, retornar un mensaje por defecto
    return "No summary available yet.";
}

/* Actualiza el resumen en la UI con el nuevo contenido editado */
function updateSummaryInUI(newSummary) {
    const summarySection = document.querySelector('.speechmatics-summary-content');
    
    if (summarySection) {
        // Agregar animación de actualización
        summarySection.style.transition = 'opacity 0.3s ease';
        summarySection.style.opacity = '0.3';
        
        setTimeout(() => {
            // Convertir markdown a HTML
            summarySection.innerHTML = markdownToHtml(newSummary);
            summarySection.style.opacity = '1';
            
            // Remover indicador previo si existe
            const existingIndicator = summarySection.parentElement.querySelector('.summary-edited-indicator');
            if (existingIndicator) {
                existingIndicator.remove();
            }
            
            // Crear el indicador de resumen editado
            const indicator = document.createElement('div');
            indicator.className = 'summary-edited-indicator';
            indicator.innerHTML = '<span class="indicator-icon">✏️</span> Summary edited via chat';
            indicator.style.cssText = 'padding: 8px 12px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; border-radius: 6px; font-size: 0.85rem; margin-bottom: 10px; display: inline-block;';
            
            // Agregar el nuevo indicador
            summarySection.parentElement.insertBefore(indicator, summarySection);
            
            // Hacer scroll al resumen actualizado
            summarySection.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }, 300);
    }
}

/* Maneja el envío de mensajes del chat */
async function handleChatMessage() {
    const message = DOM.chatInput.value.trim();
    
    if (!message) return;
    
    // Verificar que hay una transcripción cargada
    if (!AppState.lastResult || !AppState.lastResult.transcription) {
        showError('Please process an audio file first before using the chat.');
        return;
    }
    
    // Detectar si es una instrucción de edición
    const isEdit = isEditInstruction(message);
    
    // Deshabilitar input y botón mientras se procesa
    DOM.chatInput.disabled = true;
    DOM.sendChatBtn.disabled = true;
    const originalBtnText = DOM.sendChatBtn.innerHTML;
    DOM.sendChatBtn.innerHTML = createSpinnerHTML(isEdit ? 'Editing...' : 'Thinking...');
    
    // Crear elemento de mensaje del usuario
    const userMessage = createChatMessage(message, 'user');
    appendChatMessage(userMessage);

    DOM.chatInput.value = ''; // Limpiar input
    
    try {
        if (isEdit) {
            // Es una instrucción de edición - llamar al endpoint de edición
            const currentSummary = getCurrentSummary();
            
            const response = await fetch('/api/edit-summary', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    instruction: message,
                    current_summary: currentSummary,
                    context: AppState.lastResult.transcription
                })
            });
            
            const data = await response.json();
            
            if (!response.ok) {
                throw new Error(data.error || 'Error editing summary');
            }
            
            // Actualizar el resumen en la UI
            updateSummaryInUI(data.edited_summary);
            
            // Mostrar confirmación en el chat
            const confirmMessage = createChatMessage(
                'I have updated the summary based on your instruction. You can see the changes above.',
                'assistant'
            );
            appendChatMessage(confirmMessage);
            
        } else {
            // Es una pregunta normal - usar el chat estándar
            const response = await fetch('/api/chat', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    message: message,
                    context: AppState.lastResult.transcription
                })
            });
            
            const data = await response.json();
            
            if (!response.ok) {
                throw new Error(data.error || 'Error al procesar mensaje');
            }
            
            // Mostrar respuesta de la IA
            const aiMessage = createChatMessage(data.response, 'assistant');
            appendChatMessage(aiMessage);
        }
        
    } catch (error) {
        console.error('Error en chat:', error);
        const errorMessage = createChatMessage(
            `Sorry, I encountered an error: ${error.message}. Please make sure OpenAI API key is configured.`,
            'assistant'
        );
        appendChatMessage(errorMessage);
    } finally {
        // Rehabilitar input y botón
        DOM.chatInput.disabled = false;
        DOM.sendChatBtn.disabled = false;
        DOM.sendChatBtn.innerHTML = originalBtnText;
        DOM.chatInput.focus();
    }
}

/* Crea un elemento de mensaje del chat */
function createChatMessage(text, sender) {
    const messageDiv = document.createElement('div');
    messageDiv.className = `chat-message chat-message-${sender}`;
    
    const bubbleDiv = document.createElement('div');
    bubbleDiv.className = `chat-bubble chat-bubble-${sender}`;
    
    // Convertir markdown a HTML para mensajes del asistente
    if (sender === 'assistant') {
        bubbleDiv.innerHTML = markdownToHtml(text);
    } else {
        bubbleDiv.textContent = text;
    }
    
    messageDiv.appendChild(bubbleDiv);
    return messageDiv;
}

/* Agrega un mensaje al contenedor de chat */
function appendChatMessage(messageElement) {
    // Usar el contenedor existente del chat
    const messagesContainer = DOM.chatMessagesContainer;
    
    if (messagesContainer) {
        messagesContainer.appendChild(messageElement);
        // Scroll al último mensaje
        messageElement.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
}

/* Convierte markdown básico a HTML */
function markdownToHtml(text) {
    if (!text) return '';
    
    // Procesar línea por línea para manejar listas y tablas correctamente
    const lines = text.split('\n');
    const output = [];
    let inList = false;
    let listType = null; // 'ul' o 'ol'
    let inTable = false;
    let tableRows = [];
    
    for (let i = 0; i < lines.length; i++) {
        let line = lines[i];
        
        // Detectar tablas markdown (líneas que empiezan y terminan con |)
        const isTableLine = line.trim().startsWith('|') && line.trim().endsWith('|');
        const isSeparatorLine = /^\|\s*[-:]+\s*(\|\s*[-:]+\s*)*\|$/.test(line.trim());
        
        if (isTableLine && !isSeparatorLine) {
            // Es una línea de tabla (header o data)
            if (!inTable) {
                inTable = true;
                tableRows = [];
            }
            tableRows.push(line);
        } else if (isSeparatorLine && inTable) {
            // Es la línea separadora, ignorarla pero mantener inTable
            continue;
        } else {
            // No es una línea de tabla
            if (inTable) {
                // Procesar la tabla acumulada
                output.push(processMarkdownTable(tableRows));
                inTable = false;
                tableRows = [];
            }
            
            // Detectar listas con viñetas (* o -)
            const bulletMatch = line.match(/^[\*\-]\s+(.+)$/);
            // Detectar listas numeradas (1. 2. etc.)
            const numberedMatch = line.match(/^(\d+)\.\s+(.+)$/);
            
            if (bulletMatch) {
                // Es un item de lista con viñetas
                if (!inList || listType !== 'ul') {
                    if (inList) output.push(`</${listType}>`);
                    output.push('<ul>');
                    inList = true;
                    listType = 'ul';
                }
                output.push(`<li>${processInlineMarkdown(bulletMatch[1])}</li>`);
            } else if (numberedMatch) {
                // Es un item de lista numerada
                const itemNumber = parseInt(numberedMatch[1], 10);
                const itemContent = numberedMatch[2];
                if (!inList || listType !== 'ol') {
                    if (inList) {
                        output.push(`</${listType}>`);
                    }
                    const startAttr = itemNumber > 1 ? ` start="${itemNumber}"` : '';
                    output.push(`<ol${startAttr}>`);
                    inList = true;
                    listType = 'ol';
                }
                output.push(`<li>${processInlineMarkdown(itemContent)}</li>`);
            } else {
                // No es un item de lista
                if (inList) {
                    output.push(`</${listType}>`);
                    inList = false;
                    listType = null;
                }
                
                // Procesar headers
                if (line.startsWith('### ')) {
                    output.push(`<h3>${processInlineMarkdown(line.substring(4))}</h3>`);
                } else if (line.startsWith('## ')) {
                    output.push(`<h2>${processInlineMarkdown(line.substring(3))}</h2>`);
                } else if (line.startsWith('# ')) {
                    output.push(`<h1>${processInlineMarkdown(line.substring(2))}</h1>`);
                } else if (line.trim() === '') {
                    // Línea vacía - agregar espacio entre párrafos
                    output.push('<br>');
                } else {
                    // Línea normal
                    output.push(processInlineMarkdown(line));
                    // Agregar <br> solo si la siguiente línea no está vacía y no es parte de una lista
                    if (i < lines.length - 1 && lines[i + 1].trim() !== '' && 
                        !lines[i + 1].match(/^[\*\-]\s+/) && !lines[i + 1].match(/^\d+\.\s+/)) {
                        output.push('<br>');
                    }
                }
            }
        }
    }
    
    // Procesar tabla si quedó abierta al final
    if (inTable) {
        output.push(processMarkdownTable(tableRows));
    }
    
    // Cerrar lista si quedó abierta
    if (inList) {
        output.push(`</${listType}>`);
    }
    
    return output.join('');
}

/* Procesa una tabla markdown y la convierte a HTML */
function processMarkdownTable(rows) {
    if (rows.length === 0) return '';
    
    let tableHTML = '<div class="markdown-table-wrapper"><table class="markdown-table">';
    
    // La primera fila es el header
    if (rows.length > 0) {
        const headerCells = rows[0].split('|').filter(cell => cell.trim() !== '');
        tableHTML += '<thead><tr>';
        headerCells.forEach(cell => {
            tableHTML += `<th>${processInlineMarkdown(cell.trim())}</th>`;
        });
        tableHTML += '</tr></thead>';
    }
    
    // Las demás filas son el body
    if (rows.length > 1) {
        tableHTML += '<tbody>';
        for (let i = 1; i < rows.length; i++) {
            const cells = rows[i].split('|').filter(cell => cell.trim() !== '');
            tableHTML += '<tr>';
            cells.forEach(cell => {
                tableHTML += `<td>${processInlineMarkdown(cell.trim())}</td>`;
            });
            tableHTML += '</tr>';
        }
        tableHTML += '</tbody>';
    }
    
    tableHTML += '</table></div>';
    return tableHTML;
}

/* Procesa formato inline de markdown (bold, italic, etc.) */
function processInlineMarkdown(text) {
    return text
        .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>') // Bold
        .replace(/\*(.+?)\*/g, '<em>$1</em>') // Italic (solo si no es bold)
        .replace(/__(.+?)__/g, '<strong>$1</strong>') // Bold alternativo
        .replace(/_(.+?)_/g, '<em>$1</em>'); // Italic alternativo
}

/* PARTICIPANTES DE REUNION */
/* Carga usuarios disponibles basandose en el equipo seleccionado */
async function loadAvailableUsersForParticipants() {
    try {
        const user = JSON.parse(localStorage.getItem('user'));
        if (!user || !user.id) {
            Logger.log('No user found in session, skipping participants load');
            return;
        }
        
        const teamId = DOM.teamSelect ? DOM.teamSelect.value : '';
        
        if (teamId) {
            // Si hay un equipo seleccionado, cargar solo los miembros de ese equipo
            const response = await apiFetch(`/api/teams/${teamId}/members`);
            
            if (!response.ok) {
                throw new Error('Failed to load team members');
            }
            
            const data = await response.json();
            
            if (data.success && data.members) {
                // Transformar miembros del equipo al formato esperado
                // user_id es el ID del usuario, id es el ID del registro en team_members
                AppState.availableUsers = data.members
                    .filter(m => m.state === true)
                    .map(m => ({
                        id: m.user_id,
                        first_name: m.first_name,
                        last_name: m.last_name,
                        email: m.email,
                        state: m.state
                    }));
            } else {
                AppState.availableUsers = [];
            }
        } else {
            // Si es "Personal Recording", cargar todos los usuarios activos
            const response = await apiFetch('/api/users');
            
            if (!response.ok) {
                throw new Error('Failed to load users');
            }
            
            const data = await response.json();
            
            if (data.success && data.users) {
                AppState.availableUsers = data.users.filter(u => u.state === true);
            }
        }
        
        Logger.log(`Loaded ${AppState.availableUsers.length} available users for participants`);
    } catch (error) {
        console.error('Error loading users for participants:', error);
        AppState.availableUsers = [];
    }
}

/* Maneja el cambio de equipo seleccionado */
async function handleTeamChange() {
    // Limpiar participantes actuales al cambiar de equipo
    clearParticipants();
    
    // Recargar usuarios disponibles del nuevo equipo
    await loadAvailableUsersForParticipants();
    
    // Ocultar sugerencias si estaban visibles
    hideParticipantSuggestions();
}

/* Maneja el click en el boton de dropdown de participantes */
function handleParticipantsDropdownClick(e) {
    e.preventDefault();
    e.stopPropagation();
    
    // Toggle del dropdown
    if (DOM.participantsSuggestions && !DOM.participantsSuggestions.classList.contains('hidden')) {
        hideParticipantSuggestions();
    } else {
        showAllAvailableUsers();
    }
}

/* Muestra todos los usuarios disponibles del equipo */
function showAllAvailableUsers() {
    if (!DOM.participantsSuggestions) return;
    
    const currentUser = JSON.parse(localStorage.getItem('user'));
    
    // Filtrar usuarios: excluir el usuario actual y los ya agregados
    const availableToAdd = AppState.availableUsers.filter(user => {
        // Excluir el usuario actual
        if (user.id === currentUser.id) {
            return false;
        }
        // Excluir usuarios ya agregados
        if (AppState.participants.some(p => p.id === user.id)) {
            return false;
        }
        return true;
    });
    
    DOM.participantsSuggestions.innerHTML = '';
    
    if (availableToAdd.length === 0) {
        const emptyMessage = document.createElement('div');
        emptyMessage.className = 'suggestion-item suggestion-empty';
        emptyMessage.innerHTML = `
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <circle cx="12" cy="12" r="10"></circle>
                <path d="M8 12h8"></path>
            </svg>
            <div class="suggestion-info">
                <div class="suggestion-name">No more users available</div>
                <div class="suggestion-email">All team members have been added</div>
            </div>
        `;
        DOM.participantsSuggestions.appendChild(emptyMessage);
    } else {
        availableToAdd.forEach(user => {
            const item = document.createElement('div');
            item.className = 'suggestion-item';
            item.innerHTML = `
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                    <circle cx="12" cy="7" r="4"></circle>
                </svg>
                <div class="suggestion-info">
                    <div class="suggestion-name">${user.first_name} ${user.last_name}</div>
                    <div class="suggestion-email">${user.email}</div>
                </div>
            `;
            item.onclick = () => addInternalParticipant(user);
            DOM.participantsSuggestions.appendChild(item);
        });
    }
    
    DOM.participantsSuggestions.classList.remove('hidden');
    
    // Activar el boton de dropdown
    if (DOM.participantsDropdownBtn) {
        DOM.participantsDropdownBtn.classList.add('active');
    }
}

/* Busca usuarios que coincidan con el texto ingresado */
function searchUsers(searchText) {
    if (!searchText || searchText.trim().length < 2) {
        return [];
    }
    
    const search = searchText.toLowerCase().trim();
    const currentUser = JSON.parse(localStorage.getItem('user'));
    
    return AppState.availableUsers.filter(user => {
        // Excluir el usuario actual (ya está automáticamente incluido)
        if (user.id === currentUser.id) {
            return false;
        }
        
        // Excluir usuarios ya agregados
        if (AppState.participants.some(p => p.id === user.id)) {
            return false;
        }
        
        const fullName = `${user.first_name} ${user.last_name}`.toLowerCase();
        const email = (user.email || '').toLowerCase();
        
        return fullName.includes(search) || email.includes(search);
    });
}

/* Muestra las sugerencias de usuarios */
function showParticipantSuggestions(matches, searchText) {
    if (!DOM.participantsSuggestions) return;
    
    DOM.participantsSuggestions.innerHTML = '';
    
    if (matches.length === 0) {
        // Mostrar opción para agregar como externo
        const createOption = document.createElement('div');
        createOption.className = 'suggestion-item';
        createOption.innerHTML = `
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path>
                <circle cx="8.5" cy="7" r="4"></circle>
                <line x1="20" y1="8" x2="20" y2="14"></line>
                <line x1="23" y1="11" x2="17" y2="11"></line>
            </svg>
            <div class="suggestion-info">
                <div class="suggestion-name">Add "${searchText}"</div>
                <div class="suggestion-email suggestion-create">External participant</div>
            </div>
        `;
        createOption.onclick = () => addExternalParticipant(searchText);
        DOM.participantsSuggestions.appendChild(createOption);
    } else {
        matches.forEach(user => {
            const item = document.createElement('div');
            item.className = 'suggestion-item';
            item.innerHTML = `
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                    <circle cx="12" cy="7" r="4"></circle>
                </svg>
                <div class="suggestion-info">
                    <div class="suggestion-name">${user.first_name} ${user.last_name}</div>
                    <div class="suggestion-email">${user.email}</div>
                </div>
            `;
            item.onclick = () => addInternalParticipant(user);
            DOM.participantsSuggestions.appendChild(item);
        });
    }
    
    DOM.participantsSuggestions.classList.remove('hidden');
}

/* Oculta las sugerencias */
function hideParticipantSuggestions() {
    if (DOM.participantsSuggestions) {
        DOM.participantsSuggestions.classList.add('hidden');
    }
    // Desactivar el boton de dropdown
    if (DOM.participantsDropdownBtn) {
        DOM.participantsDropdownBtn.classList.remove('active');
    }
}

/* Agrega un participante interno (usuario del sistema) */
function addInternalParticipant(user) {
    const participant = {
        id: user.id,
        name: `${user.first_name} ${user.last_name}`,
        email: user.email,
        is_internal: true
    };
    
    AppState.participants.push(participant);
    renderParticipants();
    
    if (DOM.participantsInput) {
        DOM.participantsInput.value = '';
    }
    
    hideParticipantSuggestions();
}

/* Agrega un participante externo (no es usuario del sistema) */
function addExternalParticipant(name) {
    const trimmedName = name.trim();
    
    if (!trimmedName) return;
    
    // Verificar que no esté ya agregado
    if (AppState.participants.some(p => !p.is_internal && p.name.toLowerCase() === trimmedName.toLowerCase())) {
        return;
    }
    
    const participant = {
        id: null,
        name: trimmedName,
        email: null,
        is_internal: false
    };
    
    AppState.participants.push(participant);
    renderParticipants();
    
    if (DOM.participantsInput) {
        DOM.participantsInput.value = '';
    }
    
    hideParticipantSuggestions();
}

/* Remueve un participante */
function removeParticipant(index) {
    AppState.participants.splice(index, 1);
    renderParticipants();
}

/* Renderiza los chips de participantes */
function renderParticipants() {
    if (!DOM.participantsList) return;
    
    DOM.participantsList.innerHTML = '';
    
    AppState.participants.forEach((participant, index) => {
        const chip = document.createElement('div');
        chip.className = `participant-chip ${participant.is_internal ? '' : 'external'}`;
        chip.innerHTML = `
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                ${participant.is_internal ? `
                    <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                    <circle cx="12" cy="7" r="4"></circle>
                ` : `
                    <path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path>
                    <circle cx="8.5" cy="7" r="4"></circle>
                    <line x1="20" y1="8" x2="20" y2="14"></line>
                    <line x1="23" y1="11" x2="17" y2="11"></line>
                `}
            </svg>
            <span>${participant.name}</span>
            <button class="chip-remove" type="button" title="Remove participant">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <line x1="18" y1="6" x2="6" y2="18"></line>
                    <line x1="6" y1="6" x2="18" y2="18"></line>
                </svg>
            </button>
        `;
        
        const removeBtn = chip.querySelector('.chip-remove');
        removeBtn.onclick = () => removeParticipant(index);
        
        DOM.participantsList.appendChild(chip);
    });
}

/* Maneja el input de búsqueda de participantes */
function handleParticipantsInput() {
    if (!DOM.participantsInput) return;
    
    const searchText = DOM.participantsInput.value.trim();
    
    // Limpiar timeout previo
    if (AppState.participantsSearchTimeout) {
        clearTimeout(AppState.participantsSearchTimeout);
    }
    
    if (searchText.length < 2) {
        hideParticipantSuggestions();
        return;
    }
    
    // Esperar 300ms después de que el usuario deje de escribir
    AppState.participantsSearchTimeout = setTimeout(() => {
        const matches = searchUsers(searchText);
        showParticipantSuggestions(matches, searchText);
    }, 300);
}

/* Maneja el evento Enter en el input de participantes */
function handleParticipantsKeyDown(e) {
    if (e.key === 'Enter') {
        e.preventDefault();
        
        const searchText = DOM.participantsInput.value.trim();
        
        if (searchText.length >= 2) {
            const matches = searchUsers(searchText);
            
            if (matches.length > 0) {
                // Agregar el primer match
                addInternalParticipant(matches[0]);
            } else {
                // Agregar como externo
                addExternalParticipant(searchText);
            }
        }
    }
}

/* Limpia los participantes al limpiar el audio */
function clearParticipants() {
    AppState.participants = [];
    renderParticipants();
    if (DOM.participantsInput) {
        DOM.participantsInput.value = '';
    }
    hideParticipantSuggestions();
}

/* INICIALIZACIÓN */
/* Inicializa la aplicación */
// Función para cargar equipos donde el usuario es miembro o supervisor
async function loadUserTeams() {
    if (!DOM.teamSelect) return; // Si no existe el selector, salir
    
    try {
        const user = JSON.parse(localStorage.getItem('user'));
        if (!user || !user.id) {
            console.error('User session not found');
            return;
        }
        
        Logger.log('Loading teams for user:', user.id);
        
        // Usar el endpoint que devuelve equipos donde el usuario es miembro o supervisor
        const response = await fetch(`/api/user-teams?user_id=${user.id}`);
        
        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            console.error('Failed to load user teams:', response.status, errorData);
            throw new Error(errorData.error || 'Failed to load user teams');
        }
        
        const data = await response.json();
        Logger.log('Teams response:', data);
        
        if (data.success && data.teams) {
            // Limpiar opciones existentes excepto "Personal Recording"
            DOM.teamSelect.innerHTML = '<option value="">Personal Recording</option>';
            
            if (data.teams.length === 0) {
                Logger.log('User has no teams to display');
            } else {
                // Agregar equipos donde el usuario es miembro o supervisor
                data.teams.forEach(team => {
                    const option = document.createElement('option');
                    option.value = team.id;
                    option.textContent = team.name;
                    DOM.teamSelect.appendChild(option);
                    Logger.log('Added team option:', team.name);
                });
                
                Logger.log(`Loaded ${data.teams.length} teams for user`);
            }
        } else {
            console.warn('Unexpected response format:', data);
        }
        
    } catch (error) {
        console.error('Error loading user teams:', error);
        // Dejar solo la opción por defecto en caso de error
        if (DOM.teamSelect) {
            DOM.teamSelect.innerHTML = '<option value="">Personal Recording</option>';
        }
    }
}

async function initApp() {
    Logger.log('Audio Summarizer initialized');
    
    // Verificar autenticación primero
    if (!checkAuthentication()) {
        return; // Si no está autenticado, se redirige al login
    }
    
    // Iniciar renovacion automatica de token para evitar expiracion de sesion
    if (typeof SessionManager !== 'undefined' && SessionManager.startTokenRefresh) {
        SessionManager.startTokenRefresh();
    }

    await loadServerConfig();
    
    // Asegurar que el modal de cambio de contraseña esté disponible
    ensureChangePasswordModal();
    
    // Inicializar event listeners
    initializeEventListeners();
    
    // Cargar agentes disponibles
    loadUserAgents();
    
    // Cargar equipos del usuario (solo en index.html)
    if (DOM.teamSelect) {
        await loadUserTeams();
    }
    
    // Cargar usuarios disponibles para el selector de participantes (solo en index.html)
    if (DOM.participantsInput) {
        loadAvailableUsersForParticipants();
    }
    
    // Language change listener removed - app is now in English only
}

// Iniciar la aplicación cuando el DOM esté listo
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp);
} else {
    initApp();
}

/* ================================ */
/* SPEAKER MAPPING FUNCTIONALITY    */
/* ================================ */

// Estado para el mapeo de speakers
AppState.speakerMappingData = {
    recordingId: null,
    uniqueSpeakers: [],
    participants: [],
    dialogueSamples: {}
};

/**
 * Extrae speakers unicos y muestras de texto de los dialogos
 */
function extractSpeakersFromDialogues(dialogues) {
    const speakers = new Map();
    
    if (!dialogues || !Array.isArray(dialogues)) {
        return { uniqueSpeakers: [], samples: {} };
    }
    
    dialogues.forEach(dialogue => {
        const speaker = dialogue.speaker;
        if (speaker && !speakers.has(speaker)) {
            // Guardar la primera frase como muestra
            const sampleText = dialogue.text.substring(0, 150) + (dialogue.text.length > 150 ? '...' : '');
            speakers.set(speaker, sampleText);
        }
    });
    
    // Ordenar speakers naturalmente (S1, S2, S10 no S1, S10, S2)
    const sortedSpeakers = Array.from(speakers.keys()).sort((a, b) => {
        const numA = parseInt(a.replace(/\D/g, '')) || 0;
        const numB = parseInt(b.replace(/\D/g, '')) || 0;
        return numA - numB;
    });
    
    const samples = {};
    sortedSpeakers.forEach(speaker => {
        samples[speaker] = speakers.get(speaker);
    });
    
    return { uniqueSpeakers: sortedSpeakers, samples };
}

/**
 * Verifica si se debe mostrar el panel de mapeo despues de procesar
 * Retorna true si hay dialogos con speakers identificados
 */
function shouldShowSpeakerMapping(dialogues) {
    // Mostrar si hay dialogos con speakers identificados
    // Los participantes se cargan del recording despues, no del formulario
    if (!dialogues || dialogues.length === 0) return false;
    
    const { uniqueSpeakers } = extractSpeakersFromDialogues(dialogues);
    // Mostrar panel si hay al menos 1 speaker identificado
    return uniqueSpeakers.length > 0;
}

// ====================================================================
// DOCUMENT DOWNLOAD FUNCTIONALITY
// ====================================================================
/**
 * Download document in specified format
 * @param {string} type - Type of content: 'summary', 'transcription', 'report'
 * @param {string} format - Output format: 'docx', 'pdf', 'txt'
 * @param {number} id - ID of the summary/transcription/recording
 */
async function downloadDocument(type, format, id) {
    try {
        const apiBaseUrl = API_CONFIG.BASE_URL;
        
        // Get user ID from localStorage
        const user = JSON.parse(localStorage.getItem('user') || '{}');
        const userId = user.id;
        
        if (!userId) {
            throw new Error('User not authenticated');
        }
        
        let endpoint = '';
        
        switch (type) {
            case 'summary':
                endpoint = `/api/documents/summary/${id}/download`;
                break;
            case 'transcription':
                endpoint = `/api/documents/transcription/${id}/download`;
                break;
            case 'report':
                endpoint = `/api/documents/report/${id}/download`;
                break;
            default:
                throw new Error('Invalid document type');
        }
        
        const url = `${apiBaseUrl}${endpoint}?format=${format}&user_id=${userId}`;
        
        // Show loading indicator
        showDownloadLoading(true);
        
        const response = await fetch(url);
        
        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(errorData.error || 'Failed to download document');
        }
        
        // Get the filename from the Content-Disposition header
        const contentDisposition = response.headers.get('Content-Disposition');
        let filename = `document.${format}`;
        if (contentDisposition) {
            const filenameMatch = contentDisposition.match(/filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/);
            if (filenameMatch && filenameMatch[1]) {
                filename = filenameMatch[1].replace(/['"]/g, '');
            }
        }
        
        // Download the file
        const blob = await response.blob();
        const downloadUrl = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = downloadUrl;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(downloadUrl);
        a.remove();
        
        showDownloadLoading(false);
        
    } catch (error) {
        console.error('Error downloading document:', error);
        showDownloadLoading(false);
        alert(`Error downloading document: ${error.message}`);
    }
}

/**
 * Convert raw markdown content to specified format
 * @param {string} markdownContent - The markdown content to convert
 * @param {string} format - Output format: 'docx', 'pdf', 'txt'
 * @param {string} filename - Base filename for download
 */
async function convertAndDownload(markdownContent, format, filename = 'document') {
    try {
        const apiBaseUrl = API_CONFIG.BASE_URL;
        
        if (!markdownContent || markdownContent.trim() === '') {
            throw new Error('No content available to download');
        }
        
        showDownloadLoading(true);
        
        const response = await fetch(`${apiBaseUrl}/api/documents/convert`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                content: markdownContent,
                format: format,
                title: filename
            })
        });
        
        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(errorData.error || 'Failed to convert document');
        }
        
        const blob = await response.blob();
        const downloadUrl = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = downloadUrl;
        a.download = `${filename}.${format}`;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(downloadUrl);
        a.remove();
        
        showDownloadLoading(false);
        
    } catch (error) {
        console.error('Error converting document:', error);
        showDownloadLoading(false);
        alert(`Error converting document: ${error.message}`);
    }
}

/**
 * Show/hide loading indicator for downloads
 */
function showDownloadLoading(show) {
    let indicator = document.getElementById('downloadLoadingIndicator');
    
    if (show) {
        if (!indicator) {
            indicator = document.createElement('div');
            indicator.id = 'downloadLoadingIndicator';
            indicator.className = 'download-loading-indicator';
            indicator.innerHTML = `
                <div class="download-loading-content">
                    <svg class="spinner" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M12 2a10 10 0 0 1 10 10" stroke-linecap="round"/>
                    </svg>
                    <span>Generating document...</span>
                </div>
            `;
            document.body.appendChild(indicator);
        }
        indicator.classList.add('visible');
    } else {
        if (indicator) {
            indicator.classList.remove('visible');
        }
    }
}

/**
 * Create download button with dropdown for format selection
 * @param {string} type - Type of content: 'summary', 'transcription', 'report'
 * @param {number} id - ID of the content
 * @param {string} contentForDirectDownload - Raw markdown content (optional, for direct conversion)
 * @returns {string} HTML string for the download button
 */
function createDownloadButton(type, id, contentForDirectDownload = null) {
    const buttonId = `download-btn-${type}-${id || 'temp'}`;
    const dropdownId = `download-dropdown-${type}-${id || 'temp'}`;
    
    return `
        <div class="download-btn-container" style="position: relative; display: inline-block;">
            <button class="btn btn-download" id="${buttonId}" title="Download ${type}">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
                    <polyline points="7 10 12 15 17 10"/>
                    <line x1="12" y1="15" x2="12" y2="3"/>
                </svg>
                <span>Download</span>
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-left: 4px;">
                    <polyline points="6 9 12 15 18 9"/>
                </svg>
            </button>
            <div class="download-dropdown hidden" id="${dropdownId}">
                <button class="download-option" data-format="docx" data-type="${type}" data-id="${id || ''}" ${contentForDirectDownload ? `data-content="${encodeURIComponent(contentForDirectDownload)}"` : ''}>
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
                        <polyline points="14 2 14 8 20 8"/>
                    </svg>
                    <span>Word (.docx)</span>
                </button>
                <button class="download-option" data-format="pdf" data-type="${type}" data-id="${id || ''}" ${contentForDirectDownload ? `data-content="${encodeURIComponent(contentForDirectDownload)}"` : ''}>
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
                        <polyline points="14 2 14 8 20 8"/>
                        <line x1="16" y1="13" x2="8" y2="13"/>
                        <line x1="16" y1="17" x2="8" y2="17"/>
                    </svg>
                    <span>PDF (.pdf)</span>
                </button>
                <button class="download-option" data-format="txt" data-type="${type}" data-id="${id || ''}" ${contentForDirectDownload ? `data-content="${encodeURIComponent(contentForDirectDownload)}"` : ''}>
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
                        <polyline points="14 2 14 8 20 8"/>
                        <line x1="9" y1="15" x2="15" y2="15"/>
                    </svg>
                    <span>Text (.txt)</span>
                </button>
            </div>
        </div>
    `;
}

/**
 * Initialize download button event listeners for a container
 */
function initializeDownloadButtons(container) {
    // Toggle dropdown on button click
    container.querySelectorAll('.btn-download').forEach(btn => {
        btn.addEventListener('click', (e) => {
            e.stopPropagation();
            const dropdownId = btn.id.replace('download-btn-', 'download-dropdown-');
            const dropdown = document.getElementById(dropdownId);
            
            // Close all other dropdowns
            document.querySelectorAll('.download-dropdown').forEach(dd => {
                if (dd.id !== dropdownId) dd.classList.add('hidden');
            });
            
            dropdown.classList.toggle('hidden');
        });
    });
    
    // Handle format selection
    container.querySelectorAll('.download-option').forEach(option => {
        option.addEventListener('click', async (e) => {
            e.stopPropagation();
            const format = option.dataset.format;
            const type = option.dataset.type;
            const id = option.dataset.id;
            const encodedContent = option.dataset.content;
            
            // Close dropdown
            option.closest('.download-dropdown').classList.add('hidden');
            
            if (encodedContent) {
                // Direct conversion from content
                const content = decodeURIComponent(encodedContent);
                await convertAndDownload(content, format, `${type}_document`);
            } else if (id) {
                // Download from API
                await downloadDocument(type, format, id);
            }
        });
    });
}

// Close dropdowns when clicking outside
document.addEventListener('click', () => {
    document.querySelectorAll('.download-dropdown').forEach(dd => {
        dd.classList.add('hidden');
    });
});

/**
 * Parsea de forma segura una respuesta como JSON, manejando errores HTML
 * @param {Response} response - Objeto Response de fetch
 * @returns {Promise<Object>} - Objeto JSON parseado o null si falla
 */
async function safeJsonParse(response) {
    const contentType = response.headers.get('content-type');
    
    // Si no es JSON, intentar extraer mensaje de error HTML o devolver mensaje genérico
    if (!contentType || !contentType.includes('application/json')) {
        const text = await response.text();
        
        // Intentar extraer mensaje de error si es HTML
        if (text.trim().startsWith('<')) {
            // Es HTML, probablemente una página de error
            if (response.status === 413) {
                return { error: 'File too large. Please upload a smaller file.' };
            }
            return { error: `Server error (${response.status}): ${response.statusText}` };
        }
        
        // Intentar parsear como JSON de todas formas (por si acaso)
        try {
            return JSON.parse(text);
        } catch {
            return { error: `Server error (${response.status}): ${response.statusText}` };
        }
    }
    
    // Es JSON, parsear normalmente
    try {
        return await response.json();
    } catch (error) {
        console.error('Error parsing JSON response:', error);
        return { error: 'Invalid response from server' };
    }
}

// Hacer disponible globalmente para debugging y extensiones
window.AppState = AppState;
window.handleAudioFile = handleAudioFile;
window.processAudio = processAudio;
window.clearCurrentAudio = clearCurrentAudio;
window.handleMainInlineSpeakerChange = handleMainInlineSpeakerChange;
window.downloadDocument = downloadDocument;
window.convertAndDownload = convertAndDownload;
window.createDownloadButton = createDownloadButton;
window.initializeDownloadButtons = initializeDownloadButtons;