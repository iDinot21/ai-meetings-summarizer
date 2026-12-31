/* UTILITY FUNCTIONS MODULE
 * Funciones compartidas entre todos los scripts del frontend.
 * Este archivo debe cargarse ANTES que cualquier otro script que use estas funciones.
 */

// ==================== CONFIGURACION DE LOGGING ====================

/**
 * PRODUCCION: Todos los logs estan desactivados.
 * Para habilitar logs en desarrollo, cambiar ENABLE_LOGS a true.
 */
const ENABLE_LOGS = false;

/**
 * Logger silenciado para produccion.
 * Todos los metodos no hacen nada.
 */
const Logger = {
    log() {},
    warn() {},
    error() {},
    info() {},
    debug() {}
};

/**
 * Silenciar console.* en produccion para evitar filtrar informacion.
 */
if (!ENABLE_LOGS) {
    const noop = () => {};
    console.log = noop;
    console.warn = noop;
    console.info = noop;
    console.debug = noop;
    // console.error se mantiene para errores criticos que necesitan debugging
}

// ==================== FORMATEO DE DATOS ====================

/**
 * Formatea un tamano en bytes a una cadena legible
 * @param {number} bytes - Tamano en bytes
 * @returns {string} Tamano formateado (ej: "2.5 MB")
 */
function formatFileSize(bytes) {
    if (!bytes || bytes === 0) return '0 Bytes';
    
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB', 'TB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
}

/**
 * Formatea una duracion en segundos a formato MM:SS o HH:MM:SS
 * @param {number} seconds - Duracion en segundos
 * @returns {string} Duracion formateada
 */
function formatDuration(seconds) {
    if (!seconds || isNaN(seconds)) return '--:--';
    
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const secs = Math.floor(seconds % 60);
    
    if (hours > 0) {
        return `${hours}:${minutes.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
    }
    return `${minutes}:${secs.toString().padStart(2, '0')}`;
}

/**
 * Formatea una fecha ISO a formato legible
 * @param {string} dateString - Fecha en formato ISO
 * @param {Object} options - Opciones de formato
 * @returns {string} Fecha formateada
 */
function formatDate(dateString, options = {}) {
    if (!dateString) return 'N/A';
    
    const defaultOptions = {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit'
    };
    
    try {
        const date = new Date(dateString);
        return date.toLocaleDateString('en-US', { ...defaultOptions, ...options });
    } catch (e) {
        return dateString;
    }
}

// ==================== MANIPULACION DE TEXTO ====================

/**
 * Escapa caracteres HTML para prevenir XSS
 * @param {string} text - Texto a escapar
 * @returns {string} Texto escapado
 */
function escapeHtml(text) {
    if (!text) return '';
    
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

/**
 * Convierte Markdown basico a HTML
 * @param {string} text - Texto en Markdown
 * @returns {string} HTML generado
 */
function markdownToHtml(text) {
    if (!text) return '';
    
    let html = escapeHtml(text);
    
    // Headers
    html = html.replace(/^### (.+)$/gm, '<h3>$1</h3>');
    html = html.replace(/^## (.+)$/gm, '<h2>$1</h2>');
    html = html.replace(/^# (.+)$/gm, '<h1>$1</h1>');
    
    // Bold
    html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/__(.+?)__/g, '<strong>$1</strong>');
    
    // Italic
    html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');
    html = html.replace(/_(.+?)_/g, '<em>$1</em>');
    
    // Code
    html = html.replace(/`(.+?)`/g, '<code>$1</code>');
    
    // Lists (unordered)
    html = html.replace(/^\s*[-*]\s+(.+)$/gm, '<li>$1</li>');
    html = html.replace(/(<li>.*<\/li>\n?)+/g, '<ul>$&</ul>');
    
    // Lists (ordered)
    html = html.replace(/^\s*\d+\.\s+(.+)$/gm, '<li>$1</li>');
    
    // Line breaks
    html = html.replace(/\n\n/g, '</p><p>');
    html = html.replace(/\n/g, '<br>');
    
    // Wrap in paragraph if not already wrapped
    if (!html.startsWith('<')) {
        html = '<p>' + html + '</p>';
    }
    
    return html;
}

// ==================== MANIPULACION DE ARCHIVOS ====================

/**
 * Separa el nombre base y la extension de un nombre de archivo
 * @param {string} filename - Nombre del archivo
 * @returns {Object} Objeto con {base, ext}
 */
function splitNameAndExt(filename) {
    if (!filename) return { base: 'file', ext: '' };
    
    const lastDot = filename.lastIndexOf('.');
    if (lastDot <= 0 || lastDot === filename.length - 1) {
        return { base: filename, ext: '' };
    }
    
    return {
        base: filename.slice(0, lastDot),
        ext: filename.slice(lastDot)
    };
}

/**
 * Sanitiza un nombre base de archivo removiendo caracteres invalidos
 * @param {string} name - Nombre a sanitizar
 * @returns {string} Nombre sanitizado
 */
function sanitizeBaseName(name) {
    return (name || '').replace(/[\\/:*?"<>|]/g, '').replace(/\.+$/, '') || 'file';
}

/**
 * Genera un nombre de archivo unico agregando timestamp
 * @param {string} baseName - Nombre base
 * @param {string} extension - Extension del archivo
 * @returns {string} Nombre unico
 */
function generateUniqueFilename(baseName, extension) {
    const timestamp = Date.now();
    const sanitized = sanitizeBaseName(baseName);
    return `${sanitized}_${timestamp}${extension}`;
}

// ==================== UTILIDADES DE DOM ====================

/**
 * Muestra un modal de error con un mensaje
 * @param {string} message - Mensaje de error
 * @param {string} modalId - ID del modal (default: 'errorModal')
 * @param {string} messageId - ID del elemento de mensaje (default: 'errorMessage')
 */
function showError(message, modalId = 'errorModal', messageId = 'errorMessage') {
    const errorModal = document.getElementById(modalId);
    const errorMessage = document.getElementById(messageId);
    
    if (errorMessage) {
        errorMessage.textContent = message;
    }
    
    if (errorModal) {
        errorModal.classList.remove('hidden');
    } else {
        // Fallback: mostrar alert si no hay modal
        alert(message);
    }
}

/**
 * Cierra un modal de error
 * @param {string} modalId - ID del modal (default: 'errorModal')
 */
function closeErrorModal(modalId = 'errorModal') {
    const errorModal = document.getElementById(modalId);
    if (errorModal) {
        errorModal.classList.add('hidden');
    }
}

/**
 * Muestra un mensaje de exito temporal
 * @param {string} message - Mensaje a mostrar
 * @param {number} duration - Duracion en ms (default: 3000)
 */
function showSuccessMessage(message, duration = 3000) {
    // Remover mensaje anterior si existe
    const existingMessage = document.querySelector('.success-message-toast');
    if (existingMessage) {
        existingMessage.remove();
    }
    
    const messageDiv = document.createElement('div');
    messageDiv.className = 'success-message-toast';
    messageDiv.innerHTML = `
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/>
            <polyline points="22 4 12 14.01 9 11.01"/>
        </svg>
        <span>${escapeHtml(message)}</span>
    `;
    
    document.body.appendChild(messageDiv);
    
    // Trigger animation
    requestAnimationFrame(() => {
        messageDiv.classList.add('visible');
    });
    
    // Auto-remove
    setTimeout(() => {
        messageDiv.classList.remove('visible');
        setTimeout(() => messageDiv.remove(), 300);
    }, duration);
}

/**
 * Crea HTML para un spinner de carga
 * @param {string} text - Texto a mostrar junto al spinner
 * @returns {string} HTML del spinner
 */
function createSpinnerHTML(text = 'Loading...') {
    return `
        <div class="spinner-container">
            <svg class="spinner" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M12 2a10 10 0 0 1 10 10" stroke-linecap="round"/>
            </svg>
            <span>${escapeHtml(text)}</span>
        </div>
    `;
}

// ==================== UTILIDADES DE VALIDACION ====================

/**
 * Verifica si un email tiene formato valido
 * @param {string} email - Email a validar
 * @returns {boolean}
 */
function isValidEmail(email) {
    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    return emailRegex.test(email);
}

/**
 * Verifica si una cadena esta vacia o solo tiene espacios
 * @param {string} str - Cadena a verificar
 * @returns {boolean}
 */
function isEmpty(str) {
    return !str || str.trim().length === 0;
}

// ==================== UTILIDADES DE ARRAYS/OBJETOS ====================

/**
 * Agrupa un array por una propiedad
 * @param {Array} array - Array a agrupar
 * @param {string} key - Propiedad por la cual agrupar
 * @returns {Object} Objeto con grupos
 */
function groupBy(array, key) {
    return (array || []).reduce((groups, item) => {
        const groupKey = item[key];
        if (!groups[groupKey]) {
            groups[groupKey] = [];
        }
        groups[groupKey].push(item);
        return groups;
    }, {});
}

/**
 * Elimina duplicados de un array por una propiedad
 * @param {Array} array - Array con posibles duplicados
 * @param {string} key - Propiedad para identificar duplicados
 * @returns {Array} Array sin duplicados
 */
function uniqueBy(array, key) {
    const seen = new Set();
    return (array || []).filter(item => {
        const value = item[key];
        if (seen.has(value)) {
            return false;
        }
        seen.add(value);
        return true;
    });
}

// ==================== DEBOUNCE/THROTTLE ====================

/**
 * Crea una funcion debounced que retrasa la ejecucion
 * @param {Function} func - Funcion a ejecutar
 * @param {number} wait - Tiempo de espera en ms
 * @returns {Function} Funcion debounced
 */
function debounce(func, wait = 300) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

/**
 * Crea una funcion throttled que limita la frecuencia de ejecucion
 * @param {Function} func - Funcion a ejecutar
 * @param {number} limit - Tiempo minimo entre ejecuciones en ms
 * @returns {Function} Funcion throttled
 */
function throttle(func, limit = 300) {
    let inThrottle;
    return function executedFunction(...args) {
        if (!inThrottle) {
            func(...args);
            inThrottle = true;
            setTimeout(() => inThrottle = false, limit);
        }
    };
}

// ==================== EXPORTAR PARA USO GLOBAL ====================

window.Logger = Logger;
window.formatFileSize = formatFileSize;
window.formatDuration = formatDuration;
window.formatDate = formatDate;
window.escapeHtml = escapeHtml;
window.markdownToHtml = markdownToHtml;
window.splitNameAndExt = splitNameAndExt;
window.sanitizeBaseName = sanitizeBaseName;
window.generateUniqueFilename = generateUniqueFilename;
window.showError = showError;
window.closeErrorModal = closeErrorModal;
window.showSuccessMessage = showSuccessMessage;
window.createSpinnerHTML = createSpinnerHTML;
window.isValidEmail = isValidEmail;
window.isEmpty = isEmpty;
window.groupBy = groupBy;
window.uniqueBy = uniqueBy;
window.debounce = debounce;
window.throttle = throttle;




