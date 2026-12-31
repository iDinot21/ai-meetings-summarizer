/* API UTILITIES MODULE
 * Modulo centralizado para configuracion de API y manejo de sesion
 * 
 * Este archivo debe cargarse ANTES que cualquier otro script que use la API.
 */

// Configuracion de la API
const API_CONFIG = {
    // La URL base se determina automaticamente basada en el origen actual
    // Esto permite que funcione tanto en desarrollo (localhost) como en produccion
    get BASE_URL() {
        // Si hay una variable global definida, usarla (para configuracion manual)
        if (window.API_BASE_URL) {
            return window.API_BASE_URL;
        }
        // Por defecto, usar el mismo origen que la pagina
        return window.location.origin;
    },
    
    // Tiempo de espera por defecto para requests (30 segundos)
    DEFAULT_TIMEOUT: 30000,
    
    // Codigos de estado que indican sesion expirada/invalida (solo 401)
    // Nota: 403 significa "prohibido" (sin permisos), NO sesion expirada
    UNAUTHORIZED_CODES: [401],
    
    // Ruta de redireccion para login
    LOGIN_PATH: './login.html',
    
    // Configuracion de renovacion automatica de token
    // Renovar token X minutos antes de que expire (debe coincidir con JWT_AUTO_REFRESH_MINUTES del backend)
    TOKEN_REFRESH_BEFORE_EXPIRY_MS: 30 * 60 * 1000,  // 30 minutos en milisegundos
    
    // Intervalo para verificar si el token necesita renovacion (cada 5 minutos)
    TOKEN_CHECK_INTERVAL_MS: 5 * 60 * 1000
};

// Estado de la sesion
const SessionManager = {
    // ID del intervalo de verificacion de token
    _tokenCheckInterval: null,
    
    // Flag para evitar renovaciones simultaneas
    _isRefreshing: false,
    
    /**
     * Obtiene el usuario actual del localStorage
     * @returns {Object|null} Datos del usuario o null si no hay sesion
     */
    getUser() {
        try {
            const userStr = localStorage.getItem('user');
            return userStr ? JSON.parse(userStr) : null;
        } catch (error) {
            console.error('Error parsing user data:', error);
            return null;
        }
    },
    
    /**
     * Obtiene el token JWT del localStorage
     * @returns {string|null} Token JWT o null si no existe
     */
    getToken() {
        return localStorage.getItem('authToken');
    },
    
    /**
     * Guarda el token JWT en localStorage
     * @param {string} token - Token JWT a guardar
     */
    setToken(token) {
        if (token) {
            localStorage.setItem('authToken', token);
        }
    },
    
    /**
     * Guarda los datos del usuario en localStorage
     * @param {Object} user - Datos del usuario
     */
    setUser(user) {
        if (user) {
            localStorage.setItem('user', JSON.stringify(user));
            localStorage.setItem('isAuthenticated', 'true');
        }
    },
    
    /**
     * Verifica si hay una sesion activa
     * @returns {boolean}
     */
    isAuthenticated() {
        const token = this.getToken();
        const user = this.getUser();
        // Tambien verificar isAuthenticated flag para compatibilidad
        const isAuth = localStorage.getItem('isAuthenticated');
        return (token !== null && user !== null) || (isAuth === 'true' && user !== null);
    },
    
    /**
     * Limpia la sesion y redirige al login
     * @param {string} message - Mensaje opcional para mostrar
     */
    clearSession(message = null) {
        // Detener verificacion periodica de token
        this.stopTokenRefresh();
        
        localStorage.removeItem('user');
        localStorage.removeItem('isAuthenticated');
        localStorage.removeItem('authToken');
        
        if (message) {
            // Guardar mensaje para mostrar en la pagina de login
            sessionStorage.setItem('loginMessage', message);
        }
        
        // Solo redirigir si no estamos ya en la pagina de login
        if (!window.location.pathname.includes('login.html')) {
            window.location.href = API_CONFIG.LOGIN_PATH;
        }
    },
    
    /**
     * Maneja respuestas de error de autorizacion
     * Intenta renovar el token antes de redirigir al login
     * @param {Response} response - Respuesta del fetch
     * @returns {Promise<boolean>} true si la sesion fue invalidada
     */
    async handleUnauthorized(response) {
        if (API_CONFIG.UNAUTHORIZED_CODES.includes(response.status)) {
            // Intentar renovar el token antes de cerrar sesion
            const refreshed = await this.refreshToken();
            if (refreshed) {
                // Token renovado exitosamente, no cerrar sesion
                return false;
            }
            this.clearSession('Your session has expired. Please log in again.');
            return true;
        }
        return false;
    },
    
    /**
     * Decodifica el payload de un token JWT (sin verificar firma)
     * @param {string} token - Token JWT
     * @returns {Object|null} Payload decodificado o null si falla
     */
    decodeToken(token) {
        try {
            if (!token) return null;
            const parts = token.split('.');
            if (parts.length !== 3) return null;
            
            const payload = parts[1];
            // Decodificar base64url
            const base64 = payload.replace(/-/g, '+').replace(/_/g, '/');
            const jsonPayload = decodeURIComponent(
                atob(base64)
                    .split('')
                    .map(c => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2))
                    .join('')
            );
            return JSON.parse(jsonPayload);
        } catch (error) {
            console.error('Error decoding token:', error);
            return null;
        }
    },
    
    /**
     * Obtiene el tiempo restante antes de que el token expire (en ms)
     * @returns {number|null} Milisegundos restantes o null si no hay token valido
     */
    getTokenTimeRemaining() {
        const token = this.getToken();
        if (!token) return null;
        
        const payload = this.decodeToken(token);
        if (!payload || !payload.exp) return null;
        
        const expirationMs = payload.exp * 1000;
        const nowMs = Date.now();
        return expirationMs - nowMs;
    },
    
    /**
     * Verifica si el token necesita ser renovado
     * @returns {boolean} true si el token debe renovarse
     */
    shouldRefreshToken() {
        const timeRemaining = this.getTokenTimeRemaining();
        if (timeRemaining === null) return false;
        
        // Renovar si queda menos tiempo del umbral configurado
        return timeRemaining < API_CONFIG.TOKEN_REFRESH_BEFORE_EXPIRY_MS;
    },
    
    /**
     * Renueva el token JWT llamando al endpoint /api/refresh-token
     * @returns {Promise<boolean>} true si la renovacion fue exitosa
     */
    async refreshToken() {
        // Evitar renovaciones simultaneas
        if (this._isRefreshing) {
            return false;
        }
        
        const currentToken = this.getToken();
        if (!currentToken) {
            return false;
        }
        
        this._isRefreshing = true;
        
        try {
            const response = await fetch(API_CONFIG.BASE_URL + '/api/refresh-token', {
                method: 'POST',
                headers: {
                    'Authorization': `Bearer ${currentToken}`,
                    'Content-Type': 'application/json'
                }
            });
            
            if (!response.ok) {
                console.warn('Token refresh failed:', response.status);
                return false;
            }
            
            const data = await response.json();
            
            if (data.success && data.token) {
                this.setToken(data.token);
                console.log('Token renewed successfully');
                return true;
            }
            
            return false;
        } catch (error) {
            console.error('Error refreshing token:', error);
            return false;
        } finally {
            this._isRefreshing = false;
        }
    },
    
    /**
     * Verifica periodicamente si el token necesita renovacion
     * y lo renueva automaticamente si es necesario
     */
    async checkAndRefreshToken() {
        if (!this.isAuthenticated()) {
            return;
        }
        
        if (this.shouldRefreshToken()) {
            console.log('Token approaching expiration, attempting refresh...');
            await this.refreshToken();
        }
    },
    
    /**
     * Inicia la verificacion periodica del token
     * Debe llamarse al iniciar la aplicacion (despues del login)
     */
    startTokenRefresh() {
        // Detener intervalo existente si hay uno
        this.stopTokenRefresh();
        
        // Solo iniciar si hay sesion activa
        if (!this.isAuthenticated()) {
            return;
        }
        
        // Verificar inmediatamente
        this.checkAndRefreshToken();
        
        // Configurar verificacion periodica
        this._tokenCheckInterval = setInterval(() => {
            this.checkAndRefreshToken();
        }, API_CONFIG.TOKEN_CHECK_INTERVAL_MS);
        
        console.log('Token auto-refresh started');
    },
    
    /**
     * Detiene la verificacion periodica del token
     */
    stopTokenRefresh() {
        if (this._tokenCheckInterval) {
            clearInterval(this._tokenCheckInterval);
            this._tokenCheckInterval = null;
        }
    }
};

/**
 * Wrapper de fetch con manejo automatico de:
 * - URL base dinamica
 * - Token JWT en headers (Authorization: Bearer)
 * - Sesion expirada (401/403)
 * - Headers por defecto
 * - Timeout
 * 
 * @param {string} endpoint - Ruta del endpoint (con o sin barra inicial)
 * @param {Object} options - Opciones de fetch
 * @param {Object} options.timeout - Timeout en ms (default: 30000)
 * @param {boolean} options.skipAuthCheck - Si es true, no verifica autorizacion
 * @param {boolean} options.skipAuthHeader - Si es true, no agrega el header Authorization
 * @returns {Promise<Response>}
 */
async function apiFetch(endpoint, options = {}) {
    // Extraer opciones personalizadas
    const { 
        timeout = API_CONFIG.DEFAULT_TIMEOUT, 
        skipAuthCheck = false,
        skipAuthHeader = false,
        ...fetchOptions 
    } = options;
    
    // Obtener el metodo HTTP (default GET)
    const method = (fetchOptions.method || 'GET').toUpperCase();
    
    // Construir URL completa (pasa el metodo para agregar requester_id si es necesario)
    const url = buildApiUrl(endpoint, method);
    
    // Configurar headers por defecto
    const headers = new Headers(fetchOptions.headers || {});
    
    // Agregar token JWT si existe y no se salta la autenticacion
    if (!skipAuthHeader) {
        const token = SessionManager.getToken();
        if (token) {
            headers.set('Authorization', `Bearer ${token}`);
        }
    }
    
    // Solo agregar Content-Type si no es FormData (FormData establece su propio boundary)
    if (fetchOptions.body && !(fetchOptions.body instanceof FormData)) {
        if (!headers.has('Content-Type')) {
            headers.set('Content-Type', 'application/json');
        }
    }
    
    // Crear AbortController para timeout
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), timeout);
    
    try {
        let response = await fetch(url, {
            ...fetchOptions,
            headers,
            signal: controller.signal
        });
        
        clearTimeout(timeoutId);
        
        // Verificar si la sesion expiro (solo si no se salta la verificacion)
        if (!skipAuthCheck && API_CONFIG.UNAUTHORIZED_CODES.includes(response.status)) {
            // Intentar renovar el token
            const refreshed = await SessionManager.refreshToken();
            
            if (refreshed) {
                // Token renovado, reintentar la peticion original con el nuevo token
                const newHeaders = new Headers(fetchOptions.headers || {});
                const newToken = SessionManager.getToken();
                if (newToken) {
                    newHeaders.set('Authorization', `Bearer ${newToken}`);
                }
                
                // Solo agregar Content-Type si no es FormData
                if (fetchOptions.body && !(fetchOptions.body instanceof FormData)) {
                    if (!newHeaders.has('Content-Type')) {
                        newHeaders.set('Content-Type', 'application/json');
                    }
                }
                
                // Crear nuevo controller para el retry
                const retryController = new AbortController();
                const retryTimeoutId = setTimeout(() => retryController.abort(), timeout);
                
                try {
                    response = await fetch(url, {
                        ...fetchOptions,
                        headers: newHeaders,
                        signal: retryController.signal
                    });
                    clearTimeout(retryTimeoutId);
                } catch (retryError) {
                    clearTimeout(retryTimeoutId);
                    throw retryError;
                }
                
                // Si aun falla despues del refresh, cerrar sesion
                if (API_CONFIG.UNAUTHORIZED_CODES.includes(response.status)) {
                    SessionManager.clearSession('Your session has expired. Please log in again.');
                    throw new SessionExpiredError('Session expired');
                }
            } else {
                // No se pudo renovar, cerrar sesion
                SessionManager.clearSession('Your session has expired. Please log in again.');
                throw new SessionExpiredError('Session expired');
            }
        }
        
        return response;
        
    } catch (error) {
        clearTimeout(timeoutId);
        
        if (error.name === 'AbortError') {
            throw new ApiTimeoutError(`Request timeout after ${timeout}ms`);
        }
        
        throw error;
    }
}

/**
 * Construye la URL completa de la API
 * Agrega automaticamente requester_id a endpoints que lo requieren como fallback
 * @param {string} endpoint - Ruta del endpoint
 * @param {string} method - Metodo HTTP (GET, POST, etc.)
 * @returns {string} URL completa
 */
function buildApiUrl(endpoint, method = 'GET') {
    // Limpiar el endpoint
    let cleanEndpoint = endpoint.trim();
    
    // Si ya es una URL completa, devolverla tal cual
    if (cleanEndpoint.startsWith('http://') || cleanEndpoint.startsWith('https://')) {
        return cleanEndpoint;
    }
    
    // Asegurar que el endpoint comienza con /
    if (!cleanEndpoint.startsWith('/')) {
        cleanEndpoint = '/' + cleanEndpoint;
    }
    
    // Para metodos GET, agregar requester_id automaticamente si es necesario
    // Esto es un fallback para compatibilidad mientras se usa autenticacion JWT
    if (method.toUpperCase() === 'GET') {
        const user = SessionManager.getUser();
        if (user && user.id) {
            // Endpoints que requieren requester_id como fallback
            // El JWT en el header es la autenticacion principal, pero estos endpoints
            // tambien aceptan requester_id como parametro de compatibilidad
            const endpointsNeedingRequesterId = [
                '/api/users',
                '/api/agents',
                '/api/teams',
                '/api/recordings',
                '/api/documents'
            ];
            
            // Verificar si el endpoint base necesita requester_id
            const baseEndpoint = cleanEndpoint.split('?')[0];
            const needsRequesterId = endpointsNeedingRequesterId.some(ep => 
                baseEndpoint === ep || baseEndpoint.startsWith(ep + '/')
            );
            
            if (needsRequesterId) {
                // Verificar si ya tiene requester_id o user_id
                const hasRequesterId = cleanEndpoint.includes('requester_id=') || 
                                       cleanEndpoint.includes('user_id=');
                
                if (!hasRequesterId) {
                    const separator = cleanEndpoint.includes('?') ? '&' : '?';
                    cleanEndpoint = `${cleanEndpoint}${separator}requester_id=${user.id}`;
                }
            }
        }
    }
    
    return API_CONFIG.BASE_URL + cleanEndpoint;
}

/**
 * Construye una URL para archivos de uploads
 * @param {string} fileId - ID o path del archivo
 * @returns {string} URL completa del archivo
 */
function buildUploadUrl(fileId) {
    if (!fileId) return '';
    
    // Si ya es una URL completa, devolverla
    if (fileId.startsWith('http://') || fileId.startsWith('https://')) {
        return fileId;
    }
    
    // Limpiar el path
    let cleanPath = fileId.trim();
    
    // Si ya incluye 'uploads/', usarlo directamente
    if (cleanPath.startsWith('uploads/')) {
        return `${API_CONFIG.BASE_URL}/${cleanPath}`;
    }
    
    // De lo contrario, agregar el prefijo uploads/
    return `${API_CONFIG.BASE_URL}/uploads/${cleanPath}`;
}

// Errores personalizados
class SessionExpiredError extends Error {
    constructor(message) {
        super(message);
        this.name = 'SessionExpiredError';
    }
}

class ApiTimeoutError extends Error {
    constructor(message) {
        super(message);
        this.name = 'ApiTimeoutError';
    }
}

// Funciones de conveniencia para metodos HTTP comunes

/**
 * Realiza una peticion GET
 * @param {string} endpoint - Ruta del endpoint
 * @param {Object} options - Opciones adicionales
 * @returns {Promise<Response>}
 */
function apiGet(endpoint, options = {}) {
    return apiFetch(endpoint, { ...options, method: 'GET' });
}

/**
 * Realiza una peticion POST
 * @param {string} endpoint - Ruta del endpoint
 * @param {Object} body - Cuerpo de la peticion
 * @param {Object} options - Opciones adicionales
 * @returns {Promise<Response>}
 */
function apiPost(endpoint, body = null, options = {}) {
    const fetchOptions = { ...options, method: 'POST' };
    
    if (body !== null) {
        if (body instanceof FormData) {
            fetchOptions.body = body;
        } else {
            fetchOptions.body = JSON.stringify(body);
        }
    }
    
    return apiFetch(endpoint, fetchOptions);
}

/**
 * Realiza una peticion PUT
 * @param {string} endpoint - Ruta del endpoint
 * @param {Object} body - Cuerpo de la peticion
 * @param {Object} options - Opciones adicionales
 * @returns {Promise<Response>}
 */
function apiPut(endpoint, body = null, options = {}) {
    const fetchOptions = { ...options, method: 'PUT' };
    
    if (body !== null) {
        fetchOptions.body = JSON.stringify(body);
    }
    
    return apiFetch(endpoint, fetchOptions);
}

/**
 * Realiza una peticion DELETE
 * @param {string} endpoint - Ruta del endpoint
 * @param {Object} options - Opciones adicionales
 * @returns {Promise<Response>}
 */
function apiDelete(endpoint, options = {}) {
    return apiFetch(endpoint, { ...options, method: 'DELETE' });
}

/**
 * Realiza una peticion y parsea la respuesta como JSON
 * @param {string} endpoint - Ruta del endpoint
 * @param {Object} options - Opciones de fetch
 * @returns {Promise<Object>} Datos parseados
 */
async function apiJson(endpoint, options = {}) {
    const response = await apiFetch(endpoint, options);
    
    if (!response.ok) {
        const errorData = await response.json().catch(() => ({}));
        throw new ApiError(
            errorData.error || `HTTP ${response.status}`,
            response.status,
            errorData
        );
    }
    
    return response.json();
}

class ApiError extends Error {
    constructor(message, status, data = {}) {
        super(message);
        this.name = 'ApiError';
        this.status = status;
        this.data = data;
    }
}

// Exportar para uso global
window.API_CONFIG = API_CONFIG;
window.SessionManager = SessionManager;
window.apiFetch = apiFetch;
window.apiGet = apiGet;
window.apiPost = apiPost;
window.apiPut = apiPut;
window.apiDelete = apiDelete;
window.apiJson = apiJson;
window.buildApiUrl = buildApiUrl;
window.buildUploadUrl = buildUploadUrl;
window.SessionExpiredError = SessionExpiredError;
window.ApiTimeoutError = ApiTimeoutError;
window.ApiError = ApiError;