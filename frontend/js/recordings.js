// Estado del módulo de grabaciones
// Nota: splitNameAndExt y sanitizeBaseName ahora están en utils.js

const RecordingsState = {
    recordings: [],
    currentRecording: null,
    recordingToDelete: null,
    recordingToRename: null,
    user: null,
    userRole: null,
    isLoading: false,
    currentPage: 1,
    recordingsPerPage: 5,
    totalPages: 1,
    totalRecordings: 0,
    // Estado del chat
    chatEnabled: false,
    selectedTeamId: null,
    chatMessages: [],
    isChatLoading: false,
    availableAgents: []
};

// Elementos del DOM específicos de la página de grabaciones
const RecordingsDOM = {
    recordingsTableContainer: document.getElementById('recordingsTableContainer'),
    loadingPlaceholder: document.getElementById('loadingPlaceholder'),
    paginationContainer: document.getElementById('paginationContainer'),
    prevPageBtn: document.getElementById('prevPageBtn'),
    nextPageBtn: document.getElementById('nextPageBtn'),
    currentPageSpan: document.getElementById('currentPage'),
    totalPagesSpan: document.getElementById('totalPages'),
    recordingDetailsModal: document.getElementById('recordingDetailsModal'),
    recordingDetailsTitle: document.getElementById('recordingDetailsTitle'),
    recordingDetailsContent: document.getElementById('recordingDetailsContent'),
    closeRecordingDetailsBtn: document.getElementById('closeRecordingDetailsBtn'),
    closeDetailsBtn: document.getElementById('closeDetailsBtn'),
    errorModal: document.getElementById('errorModal'),
    errorMessage: document.getElementById('errorMessage'),
    closeErrorModalBtn: document.getElementById('closeErrorModalBtn'),
    closeErrorBtn: document.getElementById('closeErrorBtn'),
    deleteRecordingModal: document.getElementById('deleteRecordingModal'),
    deleteRecordingName: document.getElementById('deleteRecordingName'),
    closeDeleteRecordingModalBtn: document.getElementById('closeDeleteRecordingModalBtn'),
    cancelDeleteRecordingBtn: document.getElementById('cancelDeleteRecordingBtn'),
    confirmDeleteRecordingBtn: document.getElementById('confirmDeleteRecordingBtn'),
    renameRecordingModal: document.getElementById('renameRecordingModal'),
    renameRecordingInput: document.getElementById('renameRecordingInput'),
    renameRecordingError: document.getElementById('renameRecordingError'),
    closeRenameRecordingModalBtn: document.getElementById('closeRenameRecordingModalBtn'),
    cancelRenameRecordingBtn: document.getElementById('cancelRenameRecordingBtn'),
    confirmRenameRecordingBtn: document.getElementById('confirmRenameRecordingBtn'),
    // Elementos del chat
    teamFilterContainer: document.getElementById('teamFilterContainer'),
    teamFilter: document.getElementById('teamFilter'),
    chatMessagesContainer: document.getElementById('chatMessagesContainer'),
    chatInput: document.getElementById('chatInput'),
    sendChatBtn: document.getElementById('sendChatBtn')
};

// Verificar autenticación
// Utiliza SessionManager de api.js para gestión centralizada de sesión
function checkRecordingsPermission() {
    // Usar SessionManager si está disponible (de api.js)
    if (typeof SessionManager !== 'undefined') {
        if (!SessionManager.isAuthenticated()) {
            SessionManager.clearSession();
            return false;
        }
        
        const user = SessionManager.getUser();
        if (!user) {
            SessionManager.clearSession('Invalid session data');
            return false;
        }
        
        RecordingsState.user = user;
        RecordingsState.userRole = user.role;
        return true;
    }
    
    // Fallback al método tradicional
    const user = JSON.parse(localStorage.getItem('user'));
    
    if (!user) {
        window.location.href = './login.html';
        return false;
    }
    
    RecordingsState.user = user;
    RecordingsState.userRole = user.role;
    return true;
}

// Cargar grabaciones del usuario con paginación
async function loadRecordings() {
    RecordingsState.isLoading = true;
    try {
        const user = RecordingsState.user;
        
        if (!user || !user.id) {
            throw new Error('User not found in session');
        }
        
        // Mostrar loading y limpiar tabla actual
        if (RecordingsDOM.loadingPlaceholder) {
            RecordingsDOM.loadingPlaceholder.style.display = 'block';
        }
        
        // No ocultar el contenedor para evitar parpadeos, solo limpiar el contenido
        if (RecordingsDOM.recordingsTableContainer) {
            RecordingsDOM.recordingsTableContainer.innerHTML = '';
        }
        
        if (RecordingsDOM.paginationContainer) {
            RecordingsDOM.paginationContainer.style.display = 'none';
        }
        
        const params = new URLSearchParams({
            user_id: user.id,
            page: RecordingsState.currentPage,
            per_page: RecordingsState.recordingsPerPage
        });
        
        // Si hay un equipo seleccionado o filtro especial, agregar al filtro
        if (RecordingsState.selectedTeamId) {
            // Puede ser un número (team_id) o "personal" para grabaciones sin equipo
            params.append('team_id', RecordingsState.selectedTeamId);
        }
        
        const response = await fetch(`/api/recordings?${params.toString()}`);
        
        if (!response.ok) {
            throw new Error('Failed to load recordings');
        }
        
        const data = await response.json();
        
        Logger.log('Recordings loaded:', data);
        
        if (data.success) {
            RecordingsState.recordings = data.recordings || [];
            RecordingsState.totalRecordings = data.total || 0;
            RecordingsState.totalPages = data.pages || 1;
            RecordingsState.currentPage = data.current_page || 1;
            // Actualizar el rol desde el servidor si está disponible
            if (data.user_role !== undefined) {
                RecordingsState.userRole = data.user_role;
            }
            
            Logger.log('Total recordings:', RecordingsState.totalRecordings);
            Logger.log('User role:', RecordingsState.userRole);
            
            RecordingsState.isLoading = false;
            displayRecordingsTable(RecordingsState.recordings);
            updatePaginationControls();
            updateChatAvailability();
        } else {
            throw new Error(data.error || 'Failed to load recordings');
        }
        
    } catch (error) {
        console.error('Error loading recordings:', error);
        RecordingsState.isLoading = false;
        showError('Failed to load recordings: ' + error.message);
        displayEmptyState();
        updateChatAvailability();
    } finally {
        RecordingsState.isLoading = false;
        // Ocultar loading y mostrar tabla
        if (RecordingsDOM.loadingPlaceholder) {
            RecordingsDOM.loadingPlaceholder.style.display = 'none';
        }
        
        if (RecordingsDOM.recordingsTableContainer) {
            RecordingsDOM.recordingsTableContainer.style.display = 'block';
        }
    }
}

// Actualizar controles de paginación
function updatePaginationControls() {
    if (!RecordingsDOM.paginationContainer) return;
    
    // Mostrar u ocultar la paginación según si hay más de una página
    if (RecordingsState.totalPages > 1) {
        RecordingsDOM.paginationContainer.style.display = 'flex';
    } else {
        RecordingsDOM.paginationContainer.style.display = 'none';
        return;
    }
    
    // Actualizar texto de página actual
    if (RecordingsDOM.currentPageSpan) {
        RecordingsDOM.currentPageSpan.textContent = RecordingsState.currentPage;
    }
    
    if (RecordingsDOM.totalPagesSpan) {
        RecordingsDOM.totalPagesSpan.textContent = RecordingsState.totalPages;
    }
    
    // Actualizar estado de los botones
    if (RecordingsDOM.prevPageBtn) {
        RecordingsDOM.prevPageBtn.disabled = RecordingsState.currentPage <= 1;
    }
    
    if (RecordingsDOM.nextPageBtn) {
        RecordingsDOM.nextPageBtn.disabled = RecordingsState.currentPage >= RecordingsState.totalPages;
    }
}

// Navegar a la página anterior
function goToPreviousPage() {
    if (RecordingsState.currentPage > 1) {
        RecordingsState.currentPage--;
        loadRecordings();
    }
}

// Navegar a la página siguiente
function goToNextPage() {
    if (RecordingsState.currentPage < RecordingsState.totalPages) {
        RecordingsState.currentPage++;
        loadRecordings();
    }
}

// Mostrar tabla de grabaciones
function displayRecordingsTable(recordings) {
    Logger.log('Displaying recordings table, count:', recordings.length);
    
    if (!RecordingsDOM.recordingsTableContainer) {
        console.error('recordingsTableContainer not found');
        return;
    }
    
    if (!recordings || recordings.length === 0) {
        Logger.log('No recordings to display, showing empty state');
        displayEmptyState();
        return;
    }
    
    // Asegurar que el container esté visible
    RecordingsDOM.recordingsTableContainer.style.display = 'block';
    
    // Determinar si mostrar columna de propietario (admin o supervisor)
    const showOwner = RecordingsState.userRole === 0 || RecordingsState.userRole === 1;
    
    const tableHTML = `
        <table class="agents-table">
            <thead>
                <tr>
                    <th>Filename</th>
                    ${showOwner ? '<th>Owner</th>' : ''}
                    <th>Team</th>
                    <th>Upload Date</th>
                    <th>Duration</th>
                    <th>Actions</th>
                </tr>
            </thead>
            <tbody>
                ${recordings.map(recording => {
                    const uploadDate = formatDate(recording.upload_date);
                    const duration = formatDuration(recording.duration);
                    const ownerName = recording.owner_name || 'Unknown';
                    const ownerEmail = recording.owner_email || '';
                    const teamName = recording.team_name || 'Personal';
                    const { base: displayName } = splitNameAndExt(recording.original_filename || recording.filename || 'Unknown');
                    
                    return `
                    <tr>
                        <td>
                            <div style="display: flex; align-items: center; gap: 0.5rem;">
                                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                    <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon>
                                    <path d="M15.54 8.46a5 5 0 0 1 0 7.07"></path>
                                </svg>
                                <strong>${escapeHtml(displayName || 'Unknown')}</strong>
                            </div>
                        </td>
                        ${showOwner ? `
                        <td>
                            <div style="display: flex; flex-direction: column;">
                                <span style="font-weight: 500;">${escapeHtml(ownerName)}</span>
                                ${ownerEmail ? `<span style="font-size: 0.85rem; color: var(--text-muted);">${escapeHtml(ownerEmail)}</span>` : ''}
                            </div>
                        </td>
                        ` : ''}
                        <td>
                            <span class="provider-badge" style="background-color: ${teamName === 'Personal' ? 'var(--bg-secondary)' : '#e0f2fe'}; color: ${teamName === 'Personal' ? 'inherit' : '#0284c7'};">
                                ${escapeHtml(teamName)}
                            </span>
                        </td>
                        <td>${uploadDate}</td>
                        <td>${duration}</td>
                        <td>
                            <div class="action-buttons">
                                <button class="btn-icon btn-icon-primary" onclick="viewRecordingDetails(${recording.id})" title="View details">
                                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
                                        <circle cx="12" cy="12" r="3"></circle>
                                    </svg>
                                </button>
                                <button class="btn-icon btn-icon-secondary" onclick="openRenameRecordingModal(${recording.id})" title="Rename recording">
                                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <path d="M12 20h9"></path>
                                        <path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4Z"></path>
                                    </svg>
                                </button>
                                ${recording.file_path ? `
                                <button class="btn-icon btn-icon-primary" onclick="downloadRecording('${recording.file_path}')" title="Download recording">
                                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
                                        <polyline points="7 10 12 15 17 10"></polyline>
                                        <line x1="12" y1="15" x2="12" y2="3"></line>
                                    </svg>
                                </button>
                                ` : ''}
                                <button class="btn-icon btn-icon-danger" onclick="confirmDeleteRecording(${recording.id}, '${escapeHtml(recording.original_filename || 'Unknown')}')" title="Delete recording">
                                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <polyline points="3 6 5 6 21 6"></polyline>
                                        <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                                    </svg>
                                </button>
                            </div>
                        </td>
                    </tr>
                `}).join('')}
            </tbody>
        </table>
    `;
    
    RecordingsDOM.recordingsTableContainer.innerHTML = tableHTML;
}

// Mostrar estado vacío
function displayEmptyState() {
    if (RecordingsState.isLoading) {
        return;
    }
    Logger.log('Displaying empty state');
    
    if (!RecordingsDOM.recordingsTableContainer) return;
    
    RecordingsDOM.recordingsTableContainer.innerHTML = `
        <div class="empty-state">
            <svg width="80" height="80" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon>
                <path d="M15.54 8.46a5 5 0 0 1 0 7.07"></path>
            </svg>
            <h3>No Recordings Yet</h3>
            <p>Upload or record your first audio to see it here</p>
        </div>
    `;
    
    // Asegurar que el container esté visible
    RecordingsDOM.recordingsTableContainer.style.display = 'block';
    
    // Ocultar paginación si no hay grabaciones
    if (RecordingsDOM.paginationContainer) {
        RecordingsDOM.paginationContainer.style.display = 'none';
    }
}

// Ver detalles de la grabación
async function viewRecordingDetails(recordingId) {
    try {
        const recording = RecordingsState.recordings.find(r => r.id === recordingId);
        
        if (!recording) {
            showError('Recording not found');
            return;
        }
        
        RecordingsState.currentRecording = recording;
        
        // Actualizar el título del modal
        RecordingsDOM.recordingDetailsTitle.textContent = recording.original_filename || 'Recording Details';
        
        // Mostrar loading mientras se cargan los detalles
        RecordingsDOM.recordingDetailsContent.innerHTML = `
            <div class="skeleton-loader">
                <div class="skeleton-line title"></div>
                <div class="skeleton-line"></div>
                <div class="skeleton-line short"></div>
            </div>
        `;
        
        // Abrir el modal
        RecordingsDOM.recordingDetailsModal.classList.remove('hidden');
        
        // Cargar resumenes, transcripcion, participantes y dialogos con nombres en paralelo
        const user = RecordingsState.user;
        const [summariesResponse, participantsResponse, dialoguesWithNamesResponse] = await Promise.all([
            apiFetch(`/api/recordings/${recordingId}/summaries?requester_id=${user.id}`),
            apiFetch(`/api/recordings/${recordingId}/participants`),
            apiFetch(`/api/recordings/${recordingId}/dialogues-with-names`)
        ]);
        
        if (!summariesResponse.ok) {
            throw new Error('Failed to load recording details');
        }
        
        const data = await summariesResponse.json();
        
        // Obtener participantes (no lanzar error si falla)
        let participants = [];
        if (participantsResponse.ok) {
            const participantsData = await participantsResponse.json();
            if (participantsData.success) {
                participants = participantsData.participants || [];
            }
        }
        
        // Obtener dialogos con nombres mapeados
        let namedDialogues = null;
        if (dialoguesWithNamesResponse.ok) {
            const dialoguesData = await dialoguesWithNamesResponse.json();
            if (dialoguesData.success && dialoguesData.dialogues) {
                namedDialogues = dialoguesData.dialogues;
            }
        }
        
        Logger.log('Recording details:', data);
        Logger.log('Participants:', participants);
        
        // Enriquecer el recording con datos de transcripcion si estan disponibles
        // Priorizar dialogos con nombres mapeados si existen
        const enrichedRecording = {
            ...recording,
            language: data.transcription?.language || recording.language,
            dialogues: namedDialogues || data.transcription?.dialogues || recording.dialogues,
            transcription: data.transcription?.transcription_text || recording.transcription
        };
        
        // Mostrar los detalles
        displayRecordingDetails(enrichedRecording, data.summaries || [], data.transcription, participants);
        
    } catch (error) {
        console.error('Error loading recording details:', error);
        showError('Failed to load recording details: ' + error.message);
        closeRecordingDetailsModal();
    }
}

// Mostrar detalles de la grabación en el modal
function displayRecordingDetails(recording, summaries, transcription, participants = []) {
    
    // Actualizar cache de participantes actuales para filtrar sugerencias
    currentRecordingParticipantsCache = participants || [];
    
    // Extraer lenguaje de la transcripción si está disponible
    const language = transcription?.language || recording.language || null;
    
    // Construir la URL del audio
    let audioUrl = null;
    if (recording.file_path) {
        if (recording.file_path.startsWith('s3://')) {
            // Para archivos en S3, extraer la ruta despues del bucket
            // Formato: s3://bucket-name/recordings/file.ext -> recordings/file.ext
            const s3Parts = recording.file_path.replace('s3://', '').split('/');
            s3Parts.shift(); // Remover el nombre del bucket
            const s3FilePath = s3Parts.join('/');
            audioUrl = `/uploads/${s3FilePath}`;
        } else if (recording.file_path.startsWith('uploads/')) {
            // Si file_path ya contiene "uploads/", usar directamente
            audioUrl = `/${recording.file_path}`;
        } else if (recording.file_path.includes('/')) {
            // Si tiene prefijo (ej: recordings/file.ext), preservarlo
            audioUrl = `/uploads/${recording.file_path}`;
        } else {
            // Solo nombre de archivo, agregar prefijo recordings/
            audioUrl = `/uploads/recordings/${recording.file_path}`;
        }
    }
    
    // Reproductor de audio (aparece primero)
    const audioPlayerHTML = audioUrl ? `
        <div class="recording-audio-player">
            <h4 style="margin-bottom: var(--spacing-sm); color: var(--primary-color); font-size: 1rem; font-weight: 600;">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="vertical-align: middle; margin-right: 0.5rem;">
                    <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon>
                    <path d="M15.54 8.46a5 5 0 0 1 0 7.07"></path>
                </svg>
                Audio Player
            </h4>
            <audio id="recordingAudioPlayer" controls style="width: 100%; max-width: 100%;" preload="metadata">
                <source src="${audioUrl}" type="audio/mpeg">
                <source src="${audioUrl}" type="audio/wav">
                <source src="${audioUrl}" type="audio/flac">
                <source src="${audioUrl}" type="audio/ogg">
                Your browser does not support the audio element.
            </audio>
        </div>
    ` : '';
    
    // Información básica del recording (aparece después del reproductor)
    const infoHTML = `
        <div class="recording-info-section">
            <h4>Recording Information</h4>
            <div class="info-grid">
                <div class="info-item">
                    <strong>Upload Date:</strong>
                    <span>${formatDate(recording.upload_date)}</span>
                </div>
                <div class="info-item">
                    <strong>Duration:</strong>
                    <span>${formatDuration(recording.duration)}</span>
                </div>
                <div class="info-item">
                    <strong>Language:</strong>
                    <span>${language ? language.toUpperCase() : 'N/A'}</span>
                </div>
                <div class="info-item">
                    <strong>File Size:</strong>
                    <span>${formatFileSize(recording.file_size)}</span>
                </div>
            </div>
        </div>
    `;
    
    // Preparar HTML de participantes para incluir en el tab de transcripción
    // Verificar si el usuario puede editar participantes (admin o supervisor)
    const canEditParticipants = RecordingsState.userRole === 0 || RecordingsState.userRole === 1;
    
    // Extraer speakers únicos de los diálogos si existen
    const dialogues = recording.dialogues || transcription?.dialogues;
    let uniqueSpeakers = [];
    if (dialogues && Array.isArray(dialogues) && dialogues.length > 0) {
        const speakersSet = new Set();
        dialogues.forEach(d => {
            const speaker = d.original_speaker || d.speaker;
            if (speaker) speakersSet.add(speaker);
        });
        uniqueSpeakers = Array.from(speakersSet).sort((a, b) => {
            // Ordenar naturalmente: S1, S2, S10 en lugar de S1, S10, S2
            const aNum = parseInt(a.replace(/\D/g, '')) || 0;
            const bNum = parseInt(b.replace(/\D/g, '')) || 0;
            return aNum - bNum || a.localeCompare(b);
        });
    }
    
    let participantsHTML = '';
    const participantsList = (participants || []).map(p => {
        const isInternal = p.is_internal;
        const participantName = escapeHtml(p.name || 'Unknown');
        const participantEmail = p.email ? escapeHtml(p.email) : '';
        const participantId = p.id;
        const speakerLabel = p.speaker_label || '';
        
        const deleteButton = canEditParticipants ? `
            <button class="btn-remove-participant" data-participant-id="${participantId}" data-recording-id="${recording.id}" 
                    style="background: none; border: none; cursor: pointer; padding: 0.25rem; color: var(--danger-color); opacity: 0.7; transition: opacity 0.2s;"
                    title="Remove participant"
                    onmouseover="this.style.opacity='1'" onmouseout="this.style.opacity='0.7'">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <line x1="18" y1="6" x2="6" y2="18"></line>
                    <line x1="6" y1="6" x2="18" y2="18"></line>
                </svg>
            </button>
        ` : '';
        
        return `
            <div class="participant-item" style="display: flex; align-items: center; gap: 0.5rem; padding: 0.5rem; background: var(--bg-secondary); border-radius: 6px;">
                <div style="width: 28px; height: 28px; border-radius: 50%; background: ${isInternal ? 'var(--primary-color)' : '#64748b'}; display: flex; align-items: center; justify-content: center; color: white; font-weight: 600; font-size: 0.75rem; flex-shrink: 0;">
                    ${participantName.charAt(0).toUpperCase()}
                </div>
                <div style="flex: 1; min-width: 0;">
                    <div style="font-weight: 500; color: var(--text-color); font-size: 0.85rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">${participantName}</div>
                    ${participantEmail ? `<div style="font-size: 0.75rem; color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">${participantEmail}</div>` : ''}
                    <div style="display: flex; align-items: center; gap: 0.5rem; margin-top: 0.25rem;">
                        <span style="display: inline-flex; align-items: center; padding: 0.1rem 0.35rem; background: ${isInternal ? '#dbeafe' : '#f1f5f9'}; color: ${isInternal ? '#1e40af' : '#475569'}; border-radius: 3px; font-size: 0.65rem; font-weight: 500;">
                            ${isInternal ? 'Internal' : 'External'}
                        </span>
                        ${speakerLabel ? `<span style="display: inline-flex; align-items: center; padding: 0.1rem 0.35rem; background: #dcfce7; color: #15803d; border-radius: 3px; font-size: 0.65rem; font-weight: 500;">${escapeHtml(speakerLabel)}</span>` : ''}
                    </div>
                </div>
                ${deleteButton}
            </div>
        `;
    }).join('');
    
    // Input para añadir participantes (solo admin/supervisor)
    const teamId = recording.team_id || '';
    const teamName = recording.team_name || '';
    const addParticipantHTML = canEditParticipants ? `
        <div class="participants-input-wrapper" style="position: relative; margin-top: 0.75rem; padding-top: 0.75rem; border-top: 1px dashed var(--border-color);">
            <input type="text" 
                   id="modalParticipantsInput" 
                   class="participants-input"
                   placeholder="Type or click to select participants..."
                   data-recording-id="${recording.id}"
                   data-team-id="${teamId}"
                   autocomplete="off">
            <div id="modalParticipantsSuggestions" class="participants-suggestions hidden">
            </div>
        </div>
    ` : '';
    
    participantsHTML = `
        <div class="participants-section" style="margin-top: 1.5rem; padding-top: 1.5rem; border-top: 1px solid var(--border-color);">
            <h4 style="margin-bottom: var(--spacing-sm); color: var(--primary-color); font-size: 1rem; font-weight: 600; display: flex; align-items: center; gap: 0.5rem;">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path>
                    <circle cx="9" cy="7" r="4"></circle>
                    <path d="M23 21v-2a4 4 0 0 0-3-3.87"></path>
                    <path d="M16 3.13a4 4 0 0 1 0 7.75"></path>
                </svg>
                Participants (<span id="participantsCount">${participants?.length || 0}</span>)
            </h4>
            <div id="participantsGrid" style="max-height: 200px; overflow-y: auto; display: grid; grid-template-columns: repeat(2, 1fr); gap: 0.5rem;">
                ${participantsList || '<p style="color: var(--text-muted); font-size: 0.9rem; grid-column: span 2; text-align: center; padding: 1rem;">No participants registered</p>'}
            </div>
            ${addParticipantHTML}
        </div>
    `;
    
    // Crear tabs para resúmenes y transcripción
    let tabsHTML = '';
    let contentHTML = '';
    
    // Tab de transcripcion
    // IMPORTANTE: Priorizar recording.dialogues porque ya tiene los nombres mapeados
    // dialogues ya está definido arriba en la sección de participantes
    const transcriptionText = transcription?.transcription_text || recording.transcription;
    
    if (transcriptionText) {
        tabsHTML += `
            <button class="tab-btn active" data-tab="transcription-tab">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M9 12h6M9 16h6M17 21H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/>
                </svg>
                Transcription
            </button>
        `;
        
        // Formatear transcripcion con dialogos si estan disponibles
        let transcriptionContent = '';
        if (dialogues && Array.isArray(dialogues) && dialogues.length > 0) {
            transcriptionContent = '<div class="dialogues-container">';
            dialogues.forEach((dialogue) => {
                const originalSpeaker = dialogue.original_speaker || dialogue.speaker || '';
                const speakerName = dialogue.speaker_name || `Speaker ${originalSpeaker}`;
                const hasMapping = dialogue.speaker_name && dialogue.speaker_name !== `Speaker ${originalSpeaker}`;
                
                // Generar dropdown o texto segun permisos y participantes disponibles
                let speakerDisplayHTML = '';
                if (canEditParticipants && participants && participants.length > 0) {
                    // Encontrar el participante asignado a este speaker
                    const assignedParticipant = participants.find(p => p.speaker_label === originalSpeaker);
                    const selectedParticipantId = assignedParticipant ? assignedParticipant.id : '';
                    
                    speakerDisplayHTML = `
                        <div class="dialogue-speaker-name dialogue-speaker-editable" style="display: flex; align-items: center; gap: 0.5rem;">
                            <svg class="speaker-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                                <circle cx="12" cy="7" r="4"></circle>
                            </svg>
                            <span style="font-weight: 600; color: var(--primary-color); min-width: 30px;">${escapeHtml(originalSpeaker)}:</span>
                            <select 
                                class="inline-speaker-select"
                                data-speaker="${escapeHtml(originalSpeaker)}"
                                data-recording-id="${recording.id}"
                                onchange="handleInlineSpeakerChange(this)"
                                style="padding: 0.25rem 0.5rem; font-size: 0.8rem; border: 1px solid var(--border-color); border-radius: 4px; background: var(--bg-color); cursor: pointer; min-width: 150px;">
                                <option value="">-- Select --</option>
                                ${participants.map(p => `
                                    <option value="${p.id}" ${p.id == selectedParticipantId ? 'selected' : ''} ${p.speaker_label && p.speaker_label !== originalSpeaker ? 'disabled' : ''}>
                                        ${escapeHtml(p.name)}${p.speaker_label && p.speaker_label !== originalSpeaker ? ` (${p.speaker_label})` : ''}
                                    </option>
                                `).join('')}
                            </select>
                        </div>
                    `;
                } else {
                    // Solo mostrar texto si no puede editar
                    speakerDisplayHTML = `
                        <div class="dialogue-speaker-name ${hasMapping ? '' : 'dialogue-speaker-unknown'}">
                            <svg class="speaker-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                                <circle cx="12" cy="7" r="4"></circle>
                            </svg>
                            ${escapeHtml(speakerName)}
                        </div>
                    `;
                }
                
                transcriptionContent += `
                    <div class="dialogue-block" data-speaker="${escapeHtml(originalSpeaker)}">
                        ${speakerDisplayHTML}
                        <div class="speaker-text" style="border-left: 4px solid #08324A;">
                            ${escapeHtml(dialogue.text)}
                        </div>
                    </div>
                `;
            });
            transcriptionContent += '</div>';
        } else {
            transcriptionContent = `<div style="white-space: pre-wrap;">${escapeHtml(transcriptionText)}</div>`;
        }
        
        // Create download button for transcription - use recording.id
        // The API endpoint expects recording_id, not transcription_id
        const transcriptionDownloadBtn = recording.id ? 
            createRecordingsDownloadButton('transcription', recording.id) : 
            createRecordingsDownloadButton('transcription', null, transcriptionText);
        
        contentHTML += `
            <div class="tab-panel active" id="transcription-tab">
                <div class="transcription-header-actions" style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.75rem; padding-bottom: 0.5rem; border-bottom: 1px solid var(--border-color);">
                    <h4 style="margin: 0; font-size: 0.95rem; color: var(--primary-color);">Full Transcription</h4>
                    <div class="transcription-actions">
                        ${transcriptionDownloadBtn}
                    </div>
                </div>
                <div class="transcription-container" style="max-height: 240px; overflow-y: auto;">
                    ${transcriptionContent}
                </div>
                ${participantsHTML}
            </div>
        `;
    }
    
    // Tabs para cada resumen
    if (summaries && summaries.length > 0) {
        summaries.forEach((summary, index) => {
            const isActive = !transcriptionText && index === 0;
            const agentName = summary.agent_name || 'Default Summary';
            const provider = summary.provider || '';
            const summaryId = summary.id || `summary-${index}`;
            
            tabsHTML += `
                <button class="tab-btn ${isActive ? 'active' : ''}" data-tab="summary-${summaryId}">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M12 2L2 7l10 5 10-5-10-5z"></path>
                        <path d="M2 17l10 5 10-5"></path>
                        <path d="M2 12l10 5 10-5"></path>
                    </svg>
                    <span>${agentName}</span>
                    ${provider ? `<span class="tab-provider-badge">${provider.toUpperCase()}</span>` : ''}
                </button>
            `;
            
            const summaryContentHTML = markdownToHtml(summary.summary);
            // Create download button for this summary - use recording.id
            // The API endpoint expects recording_id, not summary_id
            const summaryDownloadBtn = recording.id ? 
                createRecordingsDownloadButton('summary', recording.id) : 
                createRecordingsDownloadButton('summary', null, summary.summary);
            
            contentHTML += `
                <div class="tab-panel ${isActive ? 'active' : ''}" id="summary-${summaryId}">
                    <div class="summary-header-actions" style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.75rem; padding-bottom: 0.5rem; border-bottom: 1px solid var(--border-color);">
                        <div style="display: flex; align-items: center; gap: 0.5rem;">
                            <span style="font-weight: 600; color: var(--primary-color); font-size: 0.95rem;">${agentName}</span>
                            ${provider ? `<span class="provider-badge" style="font-size: 0.7rem; padding: 0.15rem 0.4rem; background: var(--bg-secondary); border-radius: 4px;">${provider.toUpperCase()}</span>` : ''}
                        </div>
                        <div class="summary-actions">
                            ${summaryDownloadBtn}
                        </div>
                    </div>
                    <div class="summary-container" style="max-height: 240px; overflow-y: auto;">
                        <div class="speechmatics-summary-content">
                            ${summaryContentHTML}
                        </div>
                    </div>
                </div>
            `;
        });
    }
    
    // Si no hay transcripción ni resúmenes
    if (!transcriptionText && (!summaries || summaries.length === 0)) {
        const defaultLanguage = (language || 'en').toLowerCase();
        const teamName = recording.team_name || 'Personal';
        const teamId = recording.team_id || '';
        contentHTML = `
            <div class="empty-state">
                <svg width="60" height="60" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                    <circle cx="12" cy="12" r="10"></circle>
                    <line x1="12" y1="8" x2="12" y2="12"></line>
                    <line x1="12" y1="16" x2="12.01" y2="16"></line>
                </svg>
                <h3>No transcription or summaries available for this recording</h3>
                <p>You can process this recording now to generate a transcription and summary.</p>
                <div class="process-recording-config">
                    <label for="processLanguageSelect" class="config-label" style="display:block; margin: 1rem 0 0.5rem; font-weight:500;">
                        Transcription Language:
                    </label>
                    <select id="processLanguageSelect" class="config-select">
                        <option value="en" ${defaultLanguage === 'en' ? 'selected' : ''}>English</option>
                        <option value="es" ${defaultLanguage === 'es' ? 'selected' : ''}>Spanish</option>
                    </select>
                    <p class="form-hint" style="margin-top: 0.5rem; font-size: 0.85rem;">
                        You will be added automatically as a participant of this meeting.
                    </p>
                    <div style="margin-top: 1rem;">
                        <label for="processTeamSelect" class="config-label" style="display:block; margin-bottom: 0.5rem; font-weight:500;">
                            Team (optional):
                        </label>
                        <select id="processTeamSelect" class="config-select">
                            <option value="">Personal Recording</option>
                        </select>
                        <p class="form-hint" style="margin-top: 0.5rem; font-size: 0.85rem;">
                            Current: ${escapeHtml(teamName)}. You can move this recording to one of your teams.
                        </p>
                    </div>
                    <div style="margin-top: 1rem;">
                        <label for="processAgentSelect" class="config-label" style="display:block; margin-bottom: 0.5rem; font-weight:500;">
                            AI Agent (optional):
                        </label>
                        <select id="processAgentSelect" class="config-select">
                            <option value="">Default Model</option>
                        </select>
                        <p id="processAgentDescription" class="form-hint" style="margin-top: 0.5rem; font-size: 0.85rem;">
                            Select an agent to generate a customized summary, or use the default model.
                        </p>
                    </div>
                    <div style="margin-top: 1rem;">
                        <label for="processParticipantsInput" class="config-label" style="display:block; margin-bottom: 0.5rem; font-weight:500;">
                            Additional participants (required):
                        </label>
                        <input 
                            type="text" 
                            id="processParticipantsInput" 
                            class="form-input" 
                            placeholder="Enter names or emails, separated by commas"
                        />
                        <p class="form-hint" style="margin-top: 0.5rem; font-size: 0.85rem;">
                            Please add at least one participant besides yourself.
                        </p>
                    </div>
                    <button class="btn btn-primary" id="processRecordingBtn" style="margin-top: 1rem;">
                        <span>Process recording</span>
                    </button>
                </div>
            </div>
        `;
    }
    
    const fullHTML = `
        ${audioPlayerHTML}
        ${infoHTML}
        ${tabsHTML || contentHTML.includes('empty-state') ? '' : '<div class="content-tabs">'}
        ${tabsHTML ? `<div class="tabs-navigation">${tabsHTML}</div>` : ''}
        ${tabsHTML ? `<div class="tabs-content">${contentHTML}</div>` : contentHTML}
        ${tabsHTML ? '</div>' : ''}
    `;
    
    RecordingsDOM.recordingDetailsContent.innerHTML = fullHTML;
    
    // Agregar event listeners para las pestañas
    if (tabsHTML) {
        const tabButtons = RecordingsDOM.recordingDetailsContent.querySelectorAll('.tab-btn');
        const tabPanels = RecordingsDOM.recordingDetailsContent.querySelectorAll('.tab-panel');
        
        tabButtons.forEach(button => {
            button.addEventListener('click', () => {
                const targetTabId = button.getAttribute('data-tab');
                
                // Remover clase active de todos los botones y paneles
                tabButtons.forEach(btn => btn.classList.remove('active'));
                tabPanels.forEach(panel => panel.classList.remove('active'));
                
                // Agregar clase active al botón clickeado
                button.classList.add('active');
                
                // Mostrar el panel correspondiente
                const targetPanel = document.getElementById(targetTabId);
                if (targetPanel) {
                    targetPanel.classList.add('active');
                }
            });
        });
    }

    // Agregar listener para procesar la grabación si el botón existe
    const processBtn = document.getElementById('processRecordingBtn');
    if (processBtn) {
        processBtn.addEventListener('click', () => {
            processRecordingFromDetails(recording);
        });
    }

    // Cargar agentes para el selector específico de este modal
    const agentSelect = document.getElementById('processAgentSelect');
    if (agentSelect) {
        loadAgentsForRecordingConfig();
    }

    // Cargar equipos del usuario para el selector de team
    const teamSelect = document.getElementById('processTeamSelect');
    if (teamSelect) {
        loadTeamsForRecordingConfig(recording);
    }
    
    // Initialize download button event listeners
    initializeRecordingsDownloadButtons(RecordingsDOM.recordingDetailsContent);
}

// Cargar agentes disponibles para la configuración de procesamiento en My Recordings
async function loadAgentsForRecordingConfig() {
    try {
        const user = RecordingsState.user;
        if (!user || !user.id) return;

        const agentSelect = document.getElementById('processAgentSelect');
        const agentDescription = document.getElementById('processAgentDescription');
        if (!agentSelect || !agentDescription) return;

        const params = new URLSearchParams({
            only_active: 'true'
        });
        const response = await apiFetch(`/api/agents?${params.toString()}`);

        if (!response.ok) {
            throw new Error('Failed to load agents');
        }

        const data = await response.json();

        if (data.success && data.agents) {
            RecordingsState.availableAgents = data.agents;

            // Poblar selector local
            agentSelect.innerHTML = '';

            const defaultOption = document.createElement('option');
            defaultOption.value = '';
            defaultOption.textContent = 'Default Model';
            agentSelect.appendChild(defaultOption);

            data.agents.forEach(agent => {
                const option = document.createElement('option');
                option.value = agent.id;
                option.textContent = `${agent.name} (${agent.provider.toUpperCase()} - ${agent.model_name || 'Default Model'})`;
                option.dataset.description = agent.description || '';
                agentSelect.appendChild(option);
            });

            // Actualizar descripción al cambiar
            agentSelect.addEventListener('change', () => {
                const selected = agentSelect.options[agentSelect.selectedIndex];
                if (!selected || !selected.value) {
                    agentDescription.textContent = 'Select an agent to generate a customized summary, or use the default model.';
                    return;
                }
                const agentId = parseInt(selected.value, 10);
                const agent = RecordingsState.availableAgents.find(a => a.id === agentId);
                if (!agent) {
                    agentDescription.textContent = 'Select an agent to generate a customized summary, or use the default model.';
                    return;
                }
                const desc = agent.description || 'Brief description of this agent\'s purpose.';
                const model = agent.model_name || 'Default Model';
                const provider = agent.provider ? agent.provider.toUpperCase() : 'MODEL';
                agentDescription.innerHTML = `<strong>${agent.name}</strong><br>${desc}<br><span style="font-size:0.85rem; color:var(--text-muted);">${provider} · ${model}</span>`;
            });
        }
    } catch (error) {
        console.error('Error loading agents for My Recordings:', error);
        const agentSelect = document.getElementById('processAgentSelect');
        const agentDescription = document.getElementById('processAgentDescription');
        if (agentSelect && agentDescription) {
            agentSelect.innerHTML = '<option value="">Default Model</option>';
            agentDescription.textContent = 'Could not load agents. The default model will be used.';
        }
    }
}

// Cargar equipos disponibles del usuario para el selector de team en My Recordings
async function loadTeamsForRecordingConfig(recording) {
    try {
        const user = RecordingsState.user;
        if (!user || !user.id) return;

        const teamSelect = document.getElementById('processTeamSelect');
        if (!teamSelect) return;

        const response = await fetch(`/api/user-teams?user_id=${user.id}`);
        if (!response.ok) {
            throw new Error('Failed to load user teams');
        }

        const data = await response.json();
        if (!data.success || !Array.isArray(data.teams)) {
            return;
        }

        // Limpiar y agregar opción personal
        teamSelect.innerHTML = '<option value="">Personal Recording</option>';

        data.teams.forEach(team => {
            const option = document.createElement('option');
            option.value = team.id;
            option.textContent = team.name;
            // Preseleccionar si coincide con el team actual del recording
            if (recording.team_id && recording.team_id === team.id) {
                option.selected = true;
            }
            teamSelect.appendChild(option);
        });
    } catch (error) {
        console.error('Error loading user teams for My Recordings:', error);
    }
}

// Procesar una grabación desde el modal de detalles (transcribir + resumir)
async function processRecordingFromDetails(recording) {
    try {
        const user = RecordingsState.user;
        if (!user || !user.id) {
            showError('User session not found. Please log in again.');
            return;
        }

        const processBtn = document.getElementById('processRecordingBtn');
        const languageSelect = document.getElementById('processLanguageSelect');
        const teamSelect = document.getElementById('processTeamSelect');
        const agentSelect = document.getElementById('processAgentSelect');
        const participantsInput = document.getElementById('processParticipantsInput');

        if (!processBtn || !languageSelect) {
            showError('Processing controls are not available.');
            return;
        }

        const language = (languageSelect.value || 'en').toLowerCase();

        // Validar participantes adicionales (al menos uno)
        const rawParticipants = (participantsInput?.value || '').trim();
        const extraParticipants = rawParticipants
            ? rawParticipants.split(',').map(p => p.trim()).filter(p => p.length > 0)
            : [];

        if (extraParticipants.length === 0) {
            showError('Please add at least one participant besides yourself.');
            return;
        }

        // Obtener file_id adecuado (coincide con lo que usan /api/process y /api/process-with-agent)
        const fileId = recording.filename || (recording.file_path ? recording.file_path.split('/').pop() : null);
        if (!fileId) {
            showError('Recording file identifier not found.');
            return;
        }

        // Participantes: incluir siempre al usuario actual como interno + los externos indicados
        const participantsData = [
            {
                user_id: user.id,
                is_internal: true
            },
            ...extraParticipants.map(nameOrEmail => ({
                user_id: null,
                participant_name: nameOrEmail,
                is_internal: false
            }))
        ];

        const originalText = processBtn.textContent;
        processBtn.disabled = true;
        processBtn.textContent = 'Processing...';

        const apiBaseUrl = API_CONFIG.BASE_URL;
        // Determinar si se debe usar agente
        const selectedAgentId = agentSelect && agentSelect.value ? parseInt(agentSelect.value, 10) : null;
        const useAgent = !!selectedAgentId;

        const endpoint = useAgent ? `${apiBaseUrl}/api/process-with-agent` : `${apiBaseUrl}/api/process`;

        const payload = {
            file_id: fileId,
            recording_id: recording.id,
            language: language,
            participants: participantsData
        };

        if (useAgent) {
            payload.agent_id = selectedAgentId;
        }

        // Si el usuario cambio el team, actualizarlo antes de procesar
        if (teamSelect) {
            const selectedTeamId = teamSelect.value;
            const currentTeamId = recording.team_id ? String(recording.team_id) : '';
            if (selectedTeamId !== currentTeamId) {
                try {
                    const teamResponse = await apiFetch(`/api/recordings/${recording.id}/team`, {
                        method: 'PUT',
                        body: JSON.stringify({
                            team_id: selectedTeamId || null
                        })
                    });
                    const teamData = await teamResponse.json().catch(() => ({}));
                    if (!teamResponse.ok || !teamData.success) {
                        console.warn('Could not update recording team:', teamData.error);
                    }
                } catch (teamError) {
                    console.error('Error updating recording team:', teamError);
                }
            }
        }

        const response = await fetch(endpoint, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(payload)
        });

        let data;
        try {
            data = await response.json();
        } catch (parseError) {
            throw new Error('Server returned an unexpected response.');
        }

        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to process recording');
        }

        showSuccessMessage('Recording processed successfully');

        // Volver a cargar detalles y listado para reflejar los cambios
        await viewRecordingDetails(recording.id);
        await loadRecordings();
    } catch (error) {
        console.error('Error processing recording from My Recordings:', error);
        showError('Failed to process recording: ' + error.message);
    } finally {
        const processBtn = document.getElementById('processRecordingBtn');
        if (processBtn) {
            processBtn.disabled = false;
            processBtn.textContent = 'Process recording';
        }
    }
}

// Cerrar modal de detalles
function closeRecordingDetailsModal() {
    RecordingsDOM.recordingDetailsModal.classList.add('hidden');
    RecordingsState.currentRecording = null;
    // Limpiar cache de miembros del equipo
    teamMembersCache = [];
    currentTeamIdCache = null;
    // Limpiar cache de participantes actuales
    currentRecordingParticipantsCache = [];
}

// Descargar grabación
async function downloadRecording(filePath) {
    try {
        // Extraer la key de S3 preservando el prefijo (ej: recordings/filename.webm)
        let s3Key;
        if (filePath.startsWith('s3://')) {
            // Formato: s3://bucket-name/recordings/file.ext -> recordings/file.ext
            const s3Parts = filePath.replace('s3://', '').split('/');
            s3Parts.shift(); // Remover el nombre del bucket
            s3Key = s3Parts.join('/');
        } else if (filePath.includes('/')) {
            // Si ya tiene el prefijo (recordings/file.ext), usarlo completo
            s3Key = filePath;
        } else {
            // Solo nombre de archivo, agregar prefijo
            s3Key = `recordings/${filePath}`;
        }
        
        const downloadUrl = `/uploads/${s3Key}`;
        
        // Crear un elemento <a> temporal para forzar la descarga
        const a = document.createElement('a');
        a.href = downloadUrl;
        a.download = RecordingsState.currentRecording?.original_filename || 'recording.wav';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        
    } catch (error) {
        console.error('Error downloading recording:', error);
        showError('Failed to download recording: ' + error.message);
    }
}

// Mostrar error
function showError(message) {
    RecordingsDOM.errorMessage.textContent = message;
    RecordingsDOM.errorModal.classList.remove('hidden');
}

// Cerrar modal de error
function closeErrorModal() {
    RecordingsDOM.errorModal.classList.add('hidden');
}

// Formatear fecha
function formatDate(dateString) {
    if (!dateString) return 'N/A';
    const date = new Date(dateString);
    return date.toLocaleString('en', {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit'
    });
}

// Nota: formatDuration, formatFileSize y escapeHtml ahora están en utils.js

// Convertir markdown a HTML (función mejorada con soporte para tablas)
function markdownToHtml(text) {
    if (!text) return '';
    
    // Primero procesamos tablas antes de escapar HTML
    let processedText = text;
    
    // Detectar y procesar tablas Markdown
    processedText = processedText.replace(
        /(?:^|\n)((?:\|[^\n]+\|\n)+)/g,
        function(match, tableBlock) {
            const lines = tableBlock.trim().split('\n');
            if (lines.length < 2) return match;
            
            let tableHtml = '<div class="markdown-table-wrapper"><table class="markdown-table">';
            let isHeader = true;
            
            for (let i = 0; i < lines.length; i++) {
                const line = lines[i].trim();
                
                // Ignorar línea separadora (|---|---|)
                if (/^\|[\s\-:|]+\|$/.test(line)) {
                    isHeader = false;
                    continue;
                }
                
                // Parsear celdas
                const cells = line.split('|').slice(1, -1).map(cell => cell.trim());
                
                if (cells.length === 0) continue;
                
                if (isHeader) {
                    tableHtml += '<thead><tr>';
                    cells.forEach(cell => {
                        tableHtml += `<th>${escapeHtml(cell)}</th>`;
                    });
                    tableHtml += '</tr></thead><tbody>';
                } else {
                    tableHtml += '<tr>';
                    cells.forEach(cell => {
                        // Aplicar formato básico a las celdas
                        let cellContent = escapeHtml(cell);
                        cellContent = cellContent.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
                        cellContent = cellContent.replace(/\*(?!\*)(.+?)\*/g, '<em>$1</em>');
                        tableHtml += `<td>${cellContent}</td>`;
                    });
                    tableHtml += '</tr>';
                }
            }
            
            tableHtml += '</tbody></table></div>';
            return '\n' + tableHtml + '\n';
        }
    );
    
    // Ahora escapar HTML del resto del contenido (pero no las tablas ya procesadas)
    // Dividir por las tablas ya procesadas
    const parts = processedText.split(/(<div class="markdown-table-wrapper">[\s\S]*?<\/div>)/g);
    
    let html = parts.map(part => {
        // Si es una tabla, no escapar
        if (part.startsWith('<div class="markdown-table-wrapper">')) {
            return part;
        }
        
        // Escapar el resto
        let escaped = escapeHtml(part);
        
        // Headers
        escaped = escaped.replace(/^### (.+)$/gm, '<h3>$1</h3>');
        escaped = escaped.replace(/^## (.+)$/gm, '<h2>$1</h2>');
        escaped = escaped.replace(/^# (.+)$/gm, '<h1>$1</h1>');
    
        // Listas con guiones (-)
        escaped = escaped.replace(/(?:^|\n)((?:- .+(?:\n|$))+)/g, function(match, listBlock) {
            const items = listBlock
                .split('\n')
                .filter(line => line.trim().startsWith('-'))
                .map(line => {
                    const content = line.replace(/^- /, '').trim();
                    return `<li>${content}</li>`;
                })
                .join('');
            return `\n<ul>${items}</ul>\n`;
        });
        
        // Listas con asteriscos (*)
        escaped = escaped.replace(/(?:^|\n)((?:\* .+(?:\n|$))+)/g, function(match, listBlock) {
        const items = listBlock
            .split('\n')
            .filter(line => line.trim().startsWith('*'))
            .map(line => {
                const content = line.replace(/^\* /, '').trim();
                return `<li>${content}</li>`;
            })
            .join('');
        return `\n<ul>${items}</ul>\n`;
    });
    
        // Listas numeradas
        escaped = escaped.replace(/(?:^|\n)((?:\d+\. .+(?:\n|$))+)/g, function(match, listBlock) {
        const items = listBlock
            .split('\n')
            .filter(line => /^\d+\./.test(line.trim()))
            .map(line => {
                const content = line.replace(/^\d+\. /, '').trim();
                return `<li>${content}</li>`;
            })
            .join('');
        return `\n<ol>${items}</ol>\n`;
    });
    
        // Bold
        escaped = escaped.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    
        // Italic
        escaped = escaped.replace(/\*(?!\*)(.+?)\*/g, '<em>$1</em>');
        
        // Code inline
        escaped = escaped.replace(/`([^`]+)`/g, '<code>$1</code>');
        
        // Horizontal rule
        escaped = escaped.replace(/^---$/gm, '<hr>');
    
    // Line breaks
        escaped = escaped.replace(/\n/g, '<br>');
        
        return escaped;
    }).join('');
    
    return html;
}

// Confirmar eliminación de grabación
function confirmDeleteRecording(recordingId, recordingName) {
    const recording = RecordingsState.recordings.find(r => r.id === recordingId);
    
    if (!recording) {
        showError('Recording not found');
        return;
    }
    
    RecordingsState.recordingToDelete = recording;
    RecordingsDOM.deleteRecordingName.textContent = recordingName;
    RecordingsDOM.deleteRecordingModal.classList.remove('hidden');
}

// Cerrar modal de confirmación de eliminación
function closeDeleteRecordingModal() {
    RecordingsDOM.deleteRecordingModal.classList.add('hidden');
    RecordingsState.recordingToDelete = null;
}


function openRenameRecordingModal(recordingId) {
    const recording = RecordingsState.recordings.find(r => r.id === recordingId);
    if (!recording) {
        showError('Recording not found');
        return;
    }

    RecordingsState.recordingToRename = recording;
    if (RecordingsDOM.renameRecordingInput) {
        const { base } = splitNameAndExt(recording.original_filename || recording.filename || '');
        RecordingsDOM.renameRecordingInput.value = base;
    }
    if (RecordingsDOM.renameRecordingError) {
        RecordingsDOM.renameRecordingError.style.display = 'none';
        RecordingsDOM.renameRecordingError.textContent = '';
    }
    RecordingsDOM.renameRecordingModal.classList.remove('hidden');
}


function closeRenameRecordingModal() {
    RecordingsDOM.renameRecordingModal.classList.add('hidden');
    RecordingsState.recordingToRename = null;
    if (RecordingsDOM.renameRecordingError) {
        RecordingsDOM.renameRecordingError.style.display = 'none';
        RecordingsDOM.renameRecordingError.textContent = '';
    }
}


function showRenameError(message) {
    if (!RecordingsDOM.renameRecordingError) return;
    RecordingsDOM.renameRecordingError.textContent = message;
    RecordingsDOM.renameRecordingError.style.display = 'block';
}


async function renameRecording() {
    if (!RecordingsState.recordingToRename) {
        return;
    }

    const newNameBase = (RecordingsDOM.renameRecordingInput?.value || '').trim();
    if (!newNameBase) {
        showRenameError('Please enter a new name for the recording.');
        return;
    }
    if (newNameBase.length > 255) {
        showRenameError('The name must be 255 characters or fewer.');
        return;
    }
    if (/[\\/]/.test(newNameBase)) {
        showRenameError('The name cannot include "/" or "\\\\" characters.');
        return;
    }

    try {
        const recordingId = RecordingsState.recordingToRename.id;
        const user = RecordingsState.user;

        RecordingsDOM.confirmRenameRecordingBtn.disabled = true;
        RecordingsDOM.confirmRenameRecordingBtn.textContent = 'Saving...';

        // Conservar extensión original
        const { ext } = splitNameAndExt(RecordingsState.recordingToRename.original_filename || RecordingsState.recordingToRename.filename || '');
        const sanitizedBase = sanitizeBaseName(newNameBase);
        const finalName = `${sanitizedBase}${ext || ''}`;

        const response = await apiFetch(`/api/recordings/${recordingId}/rename`, {
            method: 'PUT',
            body: JSON.stringify({
                new_name: finalName
            })
        });

        let data;
        try {
            data = await response.json();
        } catch (parseError) {
            throw new Error('Server returned an unexpected response.');
        }
        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to rename recording');
        }

        const updatedName = data.recording?.original_filename || finalName;
        RecordingsState.recordings = RecordingsState.recordings.map(recording =>
            recording.id === recordingId
                ? { ...recording, original_filename: updatedName }
                : recording
        );

        displayRecordingsTable(RecordingsState.recordings);
        closeRenameRecordingModal();
        showSuccessMessage('Recording name updated successfully');
    } catch (error) {
        console.error('Error renaming recording:', error);
        showRenameError(error.message);
    } finally {
        if (RecordingsDOM.confirmRenameRecordingBtn) {
            RecordingsDOM.confirmRenameRecordingBtn.disabled = false;
            RecordingsDOM.confirmRenameRecordingBtn.textContent = 'Save Name';
        }
    }
}


// Eliminar grabación permanentemente
async function deleteRecording() {
    try {
        if (!RecordingsState.recordingToDelete) {
            return;
        }
        
        const recordingId = RecordingsState.recordingToDelete.id;
        const user = RecordingsState.user;
        
        // Deshabilitar botón durante el proceso
        RecordingsDOM.confirmDeleteRecordingBtn.disabled = true;
        RecordingsDOM.confirmDeleteRecordingBtn.textContent = 'Deleting...';
        
        const response = await fetch(`/api/recordings/${recordingId}?user_id=${user.id}`, {
            method: 'DELETE'
        });
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Failed to delete recording');
        }
        
        const data = await response.json();
        
        if (data.success) {
            closeDeleteRecordingModal();
            
            // Recargar la página actual o volver a la anterior si esta quedó vacía
            const remainingRecordings = RecordingsState.totalRecordings - 1;
            const maxPage = Math.ceil(remainingRecordings / RecordingsState.recordingsPerPage) || 1;
            
            if (RecordingsState.currentPage > maxPage) {
                RecordingsState.currentPage = maxPage;
            }
            
            loadRecordings();
            showSuccessMessage('Recording deleted successfully');
        } else {
            throw new Error(data.error || 'Failed to delete recording');
        }
        
    } catch (error) {
        console.error('Error deleting recording:', error);
        showError('Failed to delete recording: ' + error.message);
    } finally {
        if (RecordingsDOM.confirmDeleteRecordingBtn) {
            RecordingsDOM.confirmDeleteRecordingBtn.disabled = false;
            RecordingsDOM.confirmDeleteRecordingBtn.textContent = 'Delete Permanently';
        }
    }
}

// Nota: showSuccessMessage se usa de utils.js (toast global)

// ===== FUNCIONES DEL CHAT =====

// Cargar equipos para el selector (Admin y Supervisor)
async function loadTeamsForFilter() {
    try {
        const user = RecordingsState.user;
        const userRole = RecordingsState.userRole;
        
        // Mostrar el contenedor del filtro
        if (RecordingsDOM.teamFilterContainer) {
            RecordingsDOM.teamFilterContainer.style.display = 'block';
        }
        
        let teams = [];
        
        if (userRole === 0) {
            // Admin: cargar todos los equipos
            const response = await apiFetch('/api/teams');
            if (response.ok) {
                const data = await response.json();
                teams = data.teams || [];
            } else {
                console.error('Failed to load teams:', response.status);
            }
        } else if (userRole === 1 || userRole === 2) {
            // Supervisor: cargar equipos donde es miembro o supervisa
            const response = await apiFetch('/api/teams');
            if (response.ok) {
                const data = await response.json();
                teams = data.teams || [];
            } else {
                console.error('Failed to load teams:', response.status);
            }
        }
        
        // Poblar el selector
        if (RecordingsDOM.teamFilter) {
            if (teams.length > 0) {
                // Agregar opciones base segun el rol
                if (userRole === 0) {
                    // Admin: All Recordings + Personal Recordings + equipos
                    RecordingsDOM.teamFilter.innerHTML = `
                        <option value="all" selected>All Recordings</option>
                        <option value="personal">Personal Recordings</option>
                    `;
                    // Establecer el estado inicial para admin
                    RecordingsState.selectedTeamId = null; // null = all recordings
                } else if (userRole === 1) {
                    // Supervisor: All Recordings + Personal Recordings + equipos
                    RecordingsDOM.teamFilter.innerHTML = `
                        <option value="all" selected>All Recordings</option>
                        <option value="personal">Personal Recordings</option>
                    `;
                    RecordingsState.selectedTeamId = null;
                } else {
                    // Usuario general: All Recordings + Personal Recordings + equipos
                    RecordingsDOM.teamFilter.innerHTML = `
                        <option value="all" selected>All Recordings</option>
                        <option value="personal">Personal Recordings</option>
                    `;
                    RecordingsState.selectedTeamId = null;
                }
                
                teams.forEach(team => {
                    const option = document.createElement('option');
                    option.value = team.id;
                    option.textContent = team.name;
                    RecordingsDOM.teamFilter.appendChild(option);
                });
            } else {
                // Sin equipos, pero siempre mostrar Personal Recordings
                RecordingsDOM.teamFilter.innerHTML = `
                    <option value="all" selected>All Recordings</option>
                    <option value="personal">Personal Recordings</option>
                `;
                RecordingsState.selectedTeamId = null;
            }
        }
        
    } catch (error) {
        console.error('Error loading teams for filter:', error);
    }
}

// Habilitar o deshabilitar el chat según el rol y selección
function updateChatAvailability() {
    const userRole = RecordingsState.userRole;
    const selectedTeamId = RecordingsState.selectedTeamId;
    const teamFilterValue = RecordingsDOM.teamFilter?.value;
    
    let chatEnabled = false;
    let placeholder = 'Chat not available';
    
    // REGLA PRINCIPAL: El chat SOLO está disponible con un filtro específico
    // NUNCA está disponible con "All Recordings" (selectedTeamId === null)
    
    if (selectedTeamId === null) {
        // "All Recordings" está seleccionado - CHAT DESHABILITADO
        chatEnabled = false;
        placeholder = 'Select a specific team or "Personal" to enable chat';
    } else if (selectedTeamId === 'personal') {
        // "Personal Recordings" está seleccionado - CHAT HABILITADO
        chatEnabled = true;
        placeholder = 'Ask me anything about your personal recordings...';
    } else {
        // Un equipo específico está seleccionado - CHAT HABILITADO
        chatEnabled = true;
        placeholder = 'Ask me anything about this team\'s recordings...';
    }
    
    RecordingsState.chatEnabled = chatEnabled;
    
    if (RecordingsDOM.chatInput) {
        RecordingsDOM.chatInput.disabled = !chatEnabled;
        RecordingsDOM.chatInput.placeholder = placeholder;
    }
    
    if (RecordingsDOM.sendChatBtn) {
        RecordingsDOM.sendChatBtn.disabled = !chatEnabled;
    }
}

// Manejar cambio de equipo en el selector
function handleTeamFilterChange() {
    const selectedValue = RecordingsDOM.teamFilter?.value;
    
    // Manejar diferentes tipos de filtro
    if (selectedValue === 'all') {
        // Todas las grabaciones (sin filtro)
        RecordingsState.selectedTeamId = null;
    } else if (selectedValue === 'personal') {
        // Grabaciones personales (sin equipo)
        RecordingsState.selectedTeamId = 'personal';
    } else {
        // Equipo específico
        RecordingsState.selectedTeamId = selectedValue ? parseInt(selectedValue) : null;
    }
    
    // Reiniciar a la primera página
    RecordingsState.currentPage = 1;
    
    // Recargar las grabaciones con el nuevo filtro
    loadRecordings();
    
    // Actualizar disponibilidad del chat
    updateChatAvailability();
    
    // Limpiar mensajes del chat
    clearChatMessages();
}

// Limpiar mensajes del chat
function clearChatMessages() {
    RecordingsState.chatMessages = [];
    if (RecordingsDOM.chatMessagesContainer) {
        RecordingsDOM.chatMessagesContainer.innerHTML = '';
    }
}

// Agregar mensaje al chat
function addChatMessage(message, isUser = false) {
    const messageDiv = document.createElement('div');
    messageDiv.className = `chat-message ${isUser ? 'user-message' : 'ai-message'}`;

    const safeMessage = isUser ? escapeHtml(message) : markdownToHtml(message);
    
    messageDiv.innerHTML = `
        <div class="message-content">
            ${isUser ? `<p>${safeMessage}</p>` : safeMessage}
        </div>
    `;
    
    RecordingsDOM.chatMessagesContainer.appendChild(messageDiv);
    RecordingsDOM.chatMessagesContainer.scrollTop = RecordingsDOM.chatMessagesContainer.scrollHeight;
    
    RecordingsState.chatMessages.push({ message, isUser });
}

// Agregar mensaje de carga al chat
function addChatLoadingMessage() {
    const loadingDiv = document.createElement('div');
    loadingDiv.className = 'chat-message ai-message';
    loadingDiv.id = 'chatLoadingMessage';
    loadingDiv.innerHTML = `
        <div class="message-content">
            <div class="typing-indicator">
                <span></span>
                <span></span>
                <span></span>
            </div>
        </div>
    `;
    
    RecordingsDOM.chatMessagesContainer.appendChild(loadingDiv);
    RecordingsDOM.chatMessagesContainer.scrollTop = RecordingsDOM.chatMessagesContainer.scrollHeight;
}

// Eliminar mensaje de carga del chat
function removeChatLoadingMessage() {
    const loadingMsg = document.getElementById('chatLoadingMessage');
    if (loadingMsg) {
        loadingMsg.remove();
    }
}

// Enviar mensaje del chat
async function sendChatMessage() {
    const message = RecordingsDOM.chatInput?.value.trim();
    
    if (!message || RecordingsState.isChatLoading || !RecordingsState.chatEnabled) {
        return;
    }
    
    try {
        RecordingsState.isChatLoading = true;
        
        // Agregar mensaje del usuario
        addChatMessage(message, true);
        
        // Limpiar input
        if (RecordingsDOM.chatInput) {
            RecordingsDOM.chatInput.value = '';
        }
        
        // Deshabilitar input y botón
        if (RecordingsDOM.chatInput) RecordingsDOM.chatInput.disabled = true;
        if (RecordingsDOM.sendChatBtn) RecordingsDOM.sendChatBtn.disabled = true;
        
        // Mostrar indicador de carga
        addChatLoadingMessage();
        
        // Preparar el cuerpo de la solicitud
        const requestBody = {
            question: message,
            user_id: RecordingsState.user.id,
            user_role: RecordingsState.userRole
        };
        
        // Si hay un equipo seleccionado, agregarlo al contexto
        if (RecordingsState.selectedTeamId) {
            requestBody.team_id = RecordingsState.selectedTeamId;
        }
        
        // Enviar mensaje al backend
        const response = await fetch('/api/chat/recordings', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(requestBody)
        });
        
        if (!response.ok) {
            throw new Error('Failed to get chat response');
        }
        
        const data = await response.json();
        
        // Eliminar indicador de carga
        removeChatLoadingMessage();
        
        // Agregar respuesta de la IA
        if (data.success && data.answer) {
            addChatMessage(data.answer, false);
        } else {
            throw new Error(data.error || 'No response from AI');
        }
        
    } catch (error) {
        console.error('Error sending chat message:', error);
        removeChatLoadingMessage();
        addChatMessage('Sorry, I encountered an error processing your request. Please try again.', false);
    } finally {
        RecordingsState.isChatLoading = false;
        
        // Rehabilitar input y botón
        if (RecordingsState.chatEnabled) {
            if (RecordingsDOM.chatInput) RecordingsDOM.chatInput.disabled = false;
            if (RecordingsDOM.sendChatBtn) RecordingsDOM.sendChatBtn.disabled = false;
            if (RecordingsDOM.chatInput) RecordingsDOM.chatInput.focus();
        }
    }
}

// ==================== PARTICIPANT MANAGEMENT ====================

// Cache de usuarios para sugerencias
let usersCache = [];

// Cargar lista de usuarios para sugerencias
async function loadUsersForSuggestions() {
    try {
        const user = RecordingsState.user;
        if (!user) return;
        
        const response = await apiFetch('/api/users?include_inactive=false');
        if (response.ok) {
            const data = await response.json();
            usersCache = data.users || [];
        }
    } catch (error) {
        console.error('Error loading users for suggestions:', error);
    }
}

// Eliminar participante
async function removeParticipantFromRecording(participantId, recordingId) {
    if (!confirm('Are you sure you want to remove this participant from the recording?')) {
        return;
    }
    
    try {
        const user = RecordingsState.user;
        if (!user) return;
        
        const response = await apiFetch(
            `/api/recordings/${recordingId}/participants/${participantId}`,
            { method: 'DELETE' }
        );
        
        const data = await response.json();
        
        if (data.success) {
            // Eliminar el elemento del DOM
            const participantElement = document.querySelector(`[data-participant-id="${participantId}"]`)?.closest('.participant-item');
            if (participantElement) {
                participantElement.remove();
                
                // Actualizar contador
                const countSpan = document.getElementById('participantsCount');
                if (countSpan) {
                    const currentCount = parseInt(countSpan.textContent) || 0;
                    countSpan.textContent = Math.max(0, currentCount - 1);
                }
                
                // Mostrar mensaje si no quedan participantes
                const grid = document.getElementById('participantsGrid');
                if (grid && grid.querySelectorAll('.participant-item').length === 0) {
                    grid.innerHTML = '<p style="color: var(--text-muted); font-size: 0.9rem; grid-column: span 2; text-align: center; padding: 1rem;">No participants registered</p>';
                }
            }
        } else {
            showError(data.error || 'Failed to remove participant');
        }
    } catch (error) {
        console.error('Error removing participant:', error);
        showError('Error removing participant: ' + error.message);
    }
}

// Anadir participante a la grabacion
async function addParticipantToRecording(recordingId, participantData) {
    try {
        const user = RecordingsState.user;
        if (!user) return;
        
        const response = await apiFetch(`/api/recordings/${recordingId}/participants`, {
            method: 'POST',
            body: JSON.stringify(participantData)
        });
        
        const data = await response.json();
        
        if (data.success) {
            // Refrescar el modal para mostrar el nuevo participante
            // Re-abrir el modal con los datos actualizados
            const currentRecording = RecordingsState.currentRecording;
            if (currentRecording) {
                viewRecordingDetails(currentRecording.id);
            }
        } else {
            showError(data.error || 'Failed to add participant');
        }
    } catch (error) {
        console.error('Error adding participant:', error);
        showError('Error adding participant: ' + error.message);
    }
}

// Cache de miembros del equipo actual
let teamMembersCache = [];
let currentTeamIdCache = null;

// Cache de participantes actuales de la grabación (para filtrar sugerencias)
let currentRecordingParticipantsCache = [];

// Cargar miembros del equipo
async function loadTeamMembers(teamId) {
    if (!teamId || teamId === currentTeamIdCache) return;
    
    try {
        const user = RecordingsState.user;
        if (!user) return;
        
        const response = await apiFetch(`/api/teams/${teamId}/members`);
        if (response.ok) {
            const data = await response.json();
            teamMembersCache = data.members || [];
            currentTeamIdCache = teamId;
        }
    } catch (error) {
        console.error('Error loading team members:', error);
        teamMembersCache = [];
    }
}

// Manejar input de búsqueda de participantes
async function handleModalParticipantsInput(e) {
    const input = e.target;
    const searchText = input.value.trim().toLowerCase();
    const recordingId = input.dataset.recordingId;
    const teamId = input.dataset.teamId;
    const suggestionsContainer = document.getElementById('modalParticipantsSuggestions');
    
    if (!suggestionsContainer) return;
    
    // Cargar miembros del equipo si hay un team_id
    if (teamId && teamId !== currentTeamIdCache) {
        await loadTeamMembers(teamId);
    }
    
    // Obtener IDs de participantes ya asignados a la grabación (solo internos con user_id)
    const assignedUserIds = new Set(
        currentRecordingParticipantsCache
            .filter(p => p.is_internal && p.user_id)
            .map(p => p.user_id)
    );
    
    // Si no hay texto, mostrar miembros del equipo como sugerencias iniciales
    if (searchText.length === 0 && teamId && teamMembersCache.length > 0) {
        // Filtrar miembros del equipo que ya son participantes
        const availableTeamMembers = teamMembersCache.filter(m => {
            const memberId = m.user_id || m.id;
            return !assignedUserIds.has(memberId);
        });
        
        if (availableTeamMembers.length === 0) {
            suggestionsContainer.classList.add('hidden');
            suggestionsContainer.innerHTML = '';
            return;
        }
        
        let suggestionsHTML = `
            <div style="padding: 0.5rem 0.75rem; background: var(--bg-secondary); border-bottom: 1px solid var(--border-color); font-size: 0.75rem; font-weight: 600; color: var(--text-muted); text-transform: uppercase;">
                Team Members
            </div>
        `;
        
        availableTeamMembers.slice(0, 6).forEach(m => {
            const firstName = m.first_name || '';
            const lastName = m.last_name || '';
            suggestionsHTML += `
                <div class="suggestion-item" data-user-id="${m.user_id || m.id}" data-recording-id="${recordingId}" 
                     style="padding: 0.5rem 0.75rem; cursor: pointer; display: flex; align-items: center; gap: 0.5rem; border-bottom: 1px solid var(--border-color);"
                     onmouseover="this.style.backgroundColor='var(--bg-secondary)'" onmouseout="this.style.backgroundColor='white'">
                    <div style="width: 26px; height: 26px; border-radius: 50%; background: var(--primary-color); display: flex; align-items: center; justify-content: center; color: white; font-weight: 600; font-size: 0.7rem; flex-shrink: 0;">
                        ${firstName.charAt(0).toUpperCase()}
                    </div>
                    <div style="flex: 1; min-width: 0;">
                        <div style="font-weight: 500; font-size: 0.85rem;">${escapeHtml(firstName)} ${escapeHtml(lastName)}</div>
                        <div style="font-size: 0.7rem; color: var(--text-muted);">${escapeHtml(m.email || '')}</div>
                    </div>
                    <span style="font-size: 0.65rem; padding: 0.1rem 0.3rem; background: #dcfce7; color: #15803d; border-radius: 3px;">Team</span>
                </div>
            `;
        });
        
        suggestionsContainer.innerHTML = suggestionsHTML;
        suggestionsContainer.classList.remove('hidden');
        attachSuggestionListeners(suggestionsContainer);
        return;
    }
    
    if (searchText.length < 2) {
        suggestionsContainer.classList.add('hidden');
        suggestionsContainer.innerHTML = '';
        return;
    }
    
    // Filtrar miembros del equipo que coincidan (excluyendo los ya asignados)
    const matchingTeamMembers = teamMembersCache.filter(m => {
        const memberId = m.user_id || m.id;
        if (assignedUserIds.has(memberId)) return false; // Excluir participantes ya asignados
        const fullName = `${m.first_name || ''} ${m.last_name || ''}`.toLowerCase();
        const email = (m.email || '').toLowerCase();
        return fullName.includes(searchText) || email.includes(searchText);
    });
    
    // Filtrar otros usuarios que coincidan (excluyendo los del equipo y los ya asignados)
    const teamMemberIds = new Set(teamMembersCache.map(m => m.user_id || m.id));
    const matchingOtherUsers = usersCache.filter(u => {
        if (teamMemberIds.has(u.id)) return false; // Excluir miembros del equipo
        if (assignedUserIds.has(u.id)) return false; // Excluir participantes ya asignados
        const fullName = `${u.first_name} ${u.last_name}`.toLowerCase();
        const email = (u.email || '').toLowerCase();
        return fullName.includes(searchText) || email.includes(searchText);
    });
    
    let suggestionsHTML = '';
    
    // Añadir miembros del equipo primero
    if (matchingTeamMembers.length > 0) {
        suggestionsHTML += `
            <div style="padding: 0.4rem 0.75rem; background: var(--bg-secondary); border-bottom: 1px solid var(--border-color); font-size: 0.7rem; font-weight: 600; color: var(--text-muted); text-transform: uppercase;">
                Team Members
            </div>
        `;
        matchingTeamMembers.slice(0, 4).forEach(m => {
            const firstName = m.first_name || '';
            const lastName = m.last_name || '';
            suggestionsHTML += `
                <div class="suggestion-item" data-user-id="${m.user_id || m.id}" data-recording-id="${recordingId}" 
                     style="padding: 0.5rem 0.75rem; cursor: pointer; display: flex; align-items: center; gap: 0.5rem; border-bottom: 1px solid var(--border-color);"
                     onmouseover="this.style.backgroundColor='var(--bg-secondary)'" onmouseout="this.style.backgroundColor='white'">
                    <div style="width: 26px; height: 26px; border-radius: 50%; background: var(--primary-color); display: flex; align-items: center; justify-content: center; color: white; font-weight: 600; font-size: 0.7rem; flex-shrink: 0;">
                        ${firstName.charAt(0).toUpperCase()}
                    </div>
                    <div style="flex: 1; min-width: 0;">
                        <div style="font-weight: 500; font-size: 0.85rem;">${escapeHtml(firstName)} ${escapeHtml(lastName)}</div>
                        <div style="font-size: 0.7rem; color: var(--text-muted);">${escapeHtml(m.email || '')}</div>
                    </div>
                    <span style="font-size: 0.65rem; padding: 0.1rem 0.3rem; background: #dcfce7; color: #15803d; border-radius: 3px;">Team</span>
                </div>
            `;
        });
    }
    
    // Añadir otros usuarios
    if (matchingOtherUsers.length > 0) {
        suggestionsHTML += `
            <div style="padding: 0.4rem 0.75rem; background: var(--bg-secondary); border-bottom: 1px solid var(--border-color); font-size: 0.7rem; font-weight: 600; color: var(--text-muted); text-transform: uppercase;">
                Other Users
            </div>
        `;
        matchingOtherUsers.slice(0, 3).forEach(u => {
            suggestionsHTML += `
                <div class="suggestion-item" data-user-id="${u.id}" data-recording-id="${recordingId}" 
                     style="padding: 0.5rem 0.75rem; cursor: pointer; display: flex; align-items: center; gap: 0.5rem; border-bottom: 1px solid var(--border-color);"
                     onmouseover="this.style.backgroundColor='var(--bg-secondary)'" onmouseout="this.style.backgroundColor='white'">
                    <div style="width: 26px; height: 26px; border-radius: 50%; background: #64748b; display: flex; align-items: center; justify-content: center; color: white; font-weight: 600; font-size: 0.7rem; flex-shrink: 0;">
                        ${u.first_name.charAt(0).toUpperCase()}
                    </div>
                    <div style="flex: 1; min-width: 0;">
                        <div style="font-weight: 500; font-size: 0.85rem;">${escapeHtml(u.first_name)} ${escapeHtml(u.last_name)}</div>
                        <div style="font-size: 0.7rem; color: var(--text-muted);">${escapeHtml(u.email)}</div>
                    </div>
                    <span style="font-size: 0.65rem; padding: 0.1rem 0.3rem; background: #dbeafe; color: #1e40af; border-radius: 3px;">User</span>
                </div>
            `;
        });
    }
    
    // Opción para añadir como externo
    suggestionsHTML += `
        <div class="suggestion-item add-external" data-name="${escapeHtml(input.value.trim())}" data-recording-id="${recordingId}"
             style="padding: 0.5rem 0.75rem; cursor: pointer; display: flex; align-items: center; gap: 0.5rem; background: #f8fafc;"
             onmouseover="this.style.backgroundColor='#f1f5f9'" onmouseout="this.style.backgroundColor='#f8fafc'">
            <div style="width: 26px; height: 26px; border-radius: 50%; background: #94a3b8; display: flex; align-items: center; justify-content: center; color: white; font-weight: 600; font-size: 0.7rem; flex-shrink: 0;">
                +
            </div>
            <div style="flex: 1; min-width: 0;">
                <div style="font-weight: 500; font-size: 0.85rem;">Add "${escapeHtml(input.value.trim())}" as external</div>
                <div style="font-size: 0.7rem; color: var(--text-muted);">Press Enter or click to add</div>
            </div>
            <span style="font-size: 0.7rem; padding: 0.1rem 0.35rem; background: #f1f5f9; color: #475569; border-radius: 3px;">External</span>
        </div>
    `;
    
    suggestionsContainer.innerHTML = suggestionsHTML;
    suggestionsContainer.classList.remove('hidden');
    attachSuggestionListeners(suggestionsContainer);
}

// Función auxiliar para añadir event listeners a las sugerencias
function attachSuggestionListeners(container) {
    const input = document.getElementById('modalParticipantsInput');
    
    container.querySelectorAll('.suggestion-item').forEach(item => {
        item.addEventListener('click', () => {
            const userId = item.dataset.userId;
            const recordingId = item.dataset.recordingId;
            
            if (userId) {
                // Añadir participante interno
                addParticipantToRecording(recordingId, {
                    user_id: parseInt(userId),
                    is_internal: true
                });
            } else {
                // Añadir participante externo
                const name = item.dataset.name;
                if (name) {
                    addParticipantToRecording(recordingId, {
                        participant_name: name,
                        is_internal: false
                    });
                }
            }
            
            // Limpiar input y cerrar sugerencias
            if (input) input.value = '';
            container.classList.add('hidden');
            container.innerHTML = '';
        });
    });
}

// Manejar teclas en el input de participantes
function handleModalParticipantsKeyDown(e) {
    if (e.key === 'Enter') {
        e.preventDefault();
        const input = e.target;
        const name = input.value.trim();
        const recordingId = input.dataset.recordingId;
        
        if (name && recordingId) {
            // Añadir como externo por defecto si se presiona Enter
            addParticipantToRecording(recordingId, {
                participant_name: name,
                is_internal: false
            });
            
            input.value = '';
            const suggestionsContainer = document.getElementById('modalParticipantsSuggestions');
            if (suggestionsContainer) {
                suggestionsContainer.classList.add('hidden');
                suggestionsContainer.innerHTML = '';
            }
        }
    } else if (e.key === 'Escape') {
        const suggestionsContainer = document.getElementById('modalParticipantsSuggestions');
        if (suggestionsContainer) {
            suggestionsContainer.classList.add('hidden');
        }
    }
}

// Inicializar event listeners para participantes en el modal
function initParticipantsEventListeners() {
    // Delegación de eventos para botones de eliminar
    document.addEventListener('click', (e) => {
        const removeBtn = e.target.closest('.btn-remove-participant');
        if (removeBtn) {
            const participantId = removeBtn.dataset.participantId;
            const recordingId = removeBtn.dataset.recordingId;
            if (participantId && recordingId) {
                removeParticipantFromRecording(participantId, recordingId);
            }
        }
    });
    
    // Delegación de eventos para el input de añadir participantes
    document.addEventListener('input', (e) => {
        if (e.target.id === 'modalParticipantsInput') {
            handleModalParticipantsInput(e);
        }
    });
    
    document.addEventListener('keydown', (e) => {
        if (e.target.id === 'modalParticipantsInput') {
            handleModalParticipantsKeyDown(e);
        }
    });
    
    // Mostrar miembros del equipo al enfocar el input (si está vacío)
    document.addEventListener('focus', (e) => {
        if (e.target.id === 'modalParticipantsInput') {
            const input = e.target;
            if (!input.value.trim()) {
                // Disparar el handler para mostrar sugerencias iniciales del equipo
                handleModalParticipantsInput({ target: input });
            }
        }
    }, true);
    
    // Cerrar sugerencias al hacer clic fuera
    document.addEventListener('click', (e) => {
        if (!e.target.closest('.participants-input-wrapper')) {
            const suggestionsContainer = document.getElementById('modalParticipantsSuggestions');
            if (suggestionsContainer) {
                suggestionsContainer.classList.add('hidden');
            }
        }
    });
}

// ==================== END PARTICIPANT MANAGEMENT ====================

// ==================== SPEAKER MAPPING MANAGEMENT ====================

// Almacenar mapeos temporales antes de guardar
let tempSpeakerMappings = {};

// Manejar cambio en dropdown inline de speaker (guarda inmediatamente)
async function handleInlineSpeakerChange(selectElement) {
    const speaker = selectElement.dataset.speaker;
    const participantId = selectElement.value;
    const recordingId = parseInt(selectElement.dataset.recordingId);
    
    if (!recordingId || !speaker) return;
    
    // Deshabilitar el select mientras se guarda
    selectElement.disabled = true;
    const originalBorder = selectElement.style.border;
    selectElement.style.border = '1px solid #fbbf24';
    
    try {
        const apiBaseUrl = API_CONFIG.BASE_URL;
        
        if (participantId) {
            // Guardar el mapeo
            const response = await fetch(`${apiBaseUrl}/api/recordings/${recordingId}/speaker-mappings`, {
                method: 'PUT',
                headers: {
                    'Content-Type': 'application/json'
                },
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
                
                // Actualizar todos los dropdowns del mismo speaker
                document.querySelectorAll(`.inline-speaker-select[data-speaker="${speaker}"]`).forEach(sel => {
                    if (sel !== selectElement) {
                        sel.value = participantId;
                    }
                });
                
                // Actualizar opciones en otros speakers para mostrar que este participante ya esta asignado
                document.querySelectorAll('.inline-speaker-select').forEach(sel => {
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
            // y actualizar su speaker_label a null
            const previousParticipant = currentRecordingParticipantsCache.find(p => p.speaker_label === speaker);
            
            if (previousParticipant) {
                const response = await fetch(`${apiBaseUrl}/api/recordings/${recordingId}/speaker-mappings`, {
                    method: 'PUT',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify({
                        mappings: [{
                            participant_id: previousParticipant.id,
                            speaker_label: null
                        }],
                        reindex: true
                    })
                });
                
                if (response.ok) {
                    selectElement.style.border = '1px solid #15803d';
                    
                    // Actualizar todos los dropdowns del mismo speaker
                    document.querySelectorAll(`.inline-speaker-select[data-speaker="${speaker}"]`).forEach(sel => {
                        if (sel !== selectElement) {
                            sel.value = '';
                        }
                    });
                    
                    // Rehabilitar la opcion del participante en otros dropdowns
                    document.querySelectorAll('.inline-speaker-select').forEach(sel => {
                        const option = sel.querySelector(`option[value="${previousParticipant.id}"]`);
                        if (option && option.disabled) {
                            const participantName = option.text.split(' (')[0];
                            option.disabled = false;
                            option.text = participantName;
                        }
                    });
                    
                    // Actualizar el cache local
                    previousParticipant.speaker_label = null;
                    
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

// Hacer la funcion global
window.handleInlineSpeakerChange = handleInlineSpeakerChange;

// Manejar cambio en selector de speaker mapping
function handleSpeakerMappingChange(selectElement) {
    const speaker = selectElement.dataset.speaker;
    const participantId = selectElement.value;
    const recordingId = parseInt(selectElement.dataset.recordingId);
    
    if (!recordingId) return;
    
    // Actualizar mapeo temporal
    if (participantId) {
        tempSpeakerMappings[speaker] = parseInt(participantId);
    } else {
        delete tempSpeakerMappings[speaker];
    }
    
    // Actualizar visualmente el nombre del participante
    const option = selectElement.options[selectElement.selectedIndex];
    const participantName = option ? option.text.split(' (')[0] : '';
    
    // Buscar el span de nombre o crearlo
    let nameSpan = selectElement.parentElement.querySelector('.speaker-mapping-name');
    if (participantName && participantId) {
        if (!nameSpan) {
            nameSpan = document.createElement('span');
            nameSpan.className = 'speaker-mapping-name';
            nameSpan.style.cssText = 'font-size: 0.75rem; color: #15803d; font-weight: 500; margin-left: 0.5rem;';
            selectElement.parentElement.appendChild(nameSpan);
        }
        nameSpan.textContent = `→ ${participantName}`;
        nameSpan.style.display = 'inline';
    } else if (nameSpan) {
        nameSpan.style.display = 'none';
    }
}

// Limpiar todos los mapeos temporales
function clearSpeakerMappings(recordingId) {
    if (!confirm('Are you sure you want to clear all speaker assignments?')) {
        return;
    }
    
    tempSpeakerMappings = {};
    
    // Resetear todos los selects
    document.querySelectorAll(`.speaker-mapping-select[data-recording-id="${recordingId}"]`).forEach(select => {
        select.value = '';
        handleSpeakerMappingChange(select);
    });
}

// Guardar mapeos de speakers
async function saveSpeakerMappings(recordingId) {
    try {
        const user = RecordingsState.user;
        if (!user || !user.id) {
            showError('User session not found. Please log in again.');
            return;
        }
        
        // Construir lista de mapeos desde los selects actuales
        const mappings = [];
        document.querySelectorAll(`.speaker-mapping-select[data-recording-id="${recordingId}"]`).forEach(select => {
            const speaker = select.dataset.speaker;
            const participantId = select.value;
            
            if (participantId && speaker) {
                mappings.push({
                    participant_id: parseInt(participantId),
                    speaker_label: speaker
                });
            }
        });
        
        if (mappings.length === 0) {
            showError('Please assign at least one participant to a speaker before saving.');
            return;
        }
        
        const apiBaseUrl = API_CONFIG.BASE_URL;
        const response = await fetch(`${apiBaseUrl}/api/recordings/${recordingId}/speaker-mappings`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                mappings: mappings,
                reindex: true
            })
        });
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || 'Failed to save speaker mappings');
        }
        
        const data = await response.json();
        
        if (data.success) {
            showSuccessMessage('Speaker assignments saved successfully');
            
            // Recargar los detalles de la grabación para mostrar los nombres actualizados
            const currentRecording = RecordingsState.currentRecording;
            if (currentRecording) {
                await viewRecordingDetails(currentRecording.id);
            }
        } else {
            throw new Error(data.error || 'Failed to save speaker mappings');
        }
        
    } catch (error) {
        console.error('Error saving speaker mappings:', error);
        showError('Failed to save speaker assignments: ' + error.message);
    }
}

// Hacer funciones globales
window.handleSpeakerMappingChange = handleSpeakerMappingChange;
window.clearSpeakerMappings = clearSpeakerMappings;
window.saveSpeakerMappings = saveSpeakerMappings;

// ==================== END SPEAKER MAPPING MANAGEMENT ====================

// Inicializar event listeners
function initRecordingsEventListeners() {
    // Inicializar event listeners de participantes
    initParticipantsEventListeners();
    
    // Botones de paginación
    if (RecordingsDOM.prevPageBtn) {
        RecordingsDOM.prevPageBtn.addEventListener('click', goToPreviousPage);
    }
    
    if (RecordingsDOM.nextPageBtn) {
        RecordingsDOM.nextPageBtn.addEventListener('click', goToNextPage);
    }
    
    // Botones del modal de detalles
    if (RecordingsDOM.closeRecordingDetailsBtn) {
        RecordingsDOM.closeRecordingDetailsBtn.addEventListener('click', closeRecordingDetailsModal);
    }
    
    if (RecordingsDOM.closeDetailsBtn) {
        RecordingsDOM.closeDetailsBtn.addEventListener('click', closeRecordingDetailsModal);
    }
    
    // Cerrar modal al hacer click fuera
    if (RecordingsDOM.recordingDetailsModal) {
        RecordingsDOM.recordingDetailsModal.addEventListener('click', (e) => {
            if (e.target === RecordingsDOM.recordingDetailsModal) {
                closeRecordingDetailsModal();
            }
        });
    }
    
    // Botones del modal de error
    if (RecordingsDOM.closeErrorModalBtn) {
        RecordingsDOM.closeErrorModalBtn.addEventListener('click', closeErrorModal);
    }
    
    if (RecordingsDOM.closeErrorBtn) {
        RecordingsDOM.closeErrorBtn.addEventListener('click', closeErrorModal);
    }
    
    // Cerrar modal al hacer click fuera
    if (RecordingsDOM.errorModal) {
        RecordingsDOM.errorModal.addEventListener('click', (e) => {
            if (e.target === RecordingsDOM.errorModal) {
                closeErrorModal();
            }
        });
    }
    
    // Botones del modal de eliminación de grabación
    if (RecordingsDOM.closeDeleteRecordingModalBtn) {
        RecordingsDOM.closeDeleteRecordingModalBtn.addEventListener('click', closeDeleteRecordingModal);
    }
    
    if (RecordingsDOM.cancelDeleteRecordingBtn) {
        RecordingsDOM.cancelDeleteRecordingBtn.addEventListener('click', closeDeleteRecordingModal);
    }
    
    if (RecordingsDOM.confirmDeleteRecordingBtn) {
        RecordingsDOM.confirmDeleteRecordingBtn.addEventListener('click', deleteRecording);
    }
    
    // Cerrar modal de eliminación al hacer click fuera
    if (RecordingsDOM.deleteRecordingModal) {
        RecordingsDOM.deleteRecordingModal.addEventListener('click', (e) => {
            if (e.target === RecordingsDOM.deleteRecordingModal) {
                closeDeleteRecordingModal();
            }
        });
    }

    // Modal de renombrar grabación
    if (RecordingsDOM.closeRenameRecordingModalBtn) {
        RecordingsDOM.closeRenameRecordingModalBtn.addEventListener('click', closeRenameRecordingModal);
    }
    if (RecordingsDOM.cancelRenameRecordingBtn) {
        RecordingsDOM.cancelRenameRecordingBtn.addEventListener('click', closeRenameRecordingModal);
    }
    if (RecordingsDOM.confirmRenameRecordingBtn) {
        RecordingsDOM.confirmRenameRecordingBtn.addEventListener('click', renameRecording);
    }
    if (RecordingsDOM.renameRecordingModal) {
        RecordingsDOM.renameRecordingModal.addEventListener('click', (e) => {
            if (e.target === RecordingsDOM.renameRecordingModal) {
                closeRenameRecordingModal();
            }
        });
    }
    
    // Event listeners del chat
    if (RecordingsDOM.sendChatBtn) {
        RecordingsDOM.sendChatBtn.addEventListener('click', sendChatMessage);
    }
    
    if (RecordingsDOM.chatInput) {
        RecordingsDOM.chatInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                sendChatMessage();
            }
        });
    }
    
    if (RecordingsDOM.teamFilter) {
        RecordingsDOM.teamFilter.addEventListener('change', handleTeamFilterChange);
    }
}

// Inicializar página de grabaciones
async function initRecordingsPage() {
    Logger.log('Recordings page initialized');
    
    // Verificar permisos
    if (!checkRecordingsPermission()) {
        return;
    }
    
    // Iniciar renovacion automatica de token para evitar expiracion de sesion
    if (typeof SessionManager !== 'undefined' && SessionManager.startTokenRefresh) {
        SessionManager.startTokenRefresh();
    }
    
    // Inicializar event listeners
    initRecordingsEventListeners();
    
    // Cargar equipos para el filtro (solo admin y supervisor)
    await loadTeamsForFilter();
    
    // Cargar usuarios para sugerencias de participantes (solo admin y supervisor)
    if (RecordingsState.userRole === 0 || RecordingsState.userRole === 1) {
        loadUsersForSuggestions();
    }
    
    // Escuchar cambios de idioma
    window.addEventListener('languageChanged', () => {
        // Recargar la tabla de grabaciones para aplicar traducciones
        if (RecordingsState.recordings && RecordingsState.recordings.length > 0) {
            displayRecordingsTable(RecordingsState.recordings);
            updatePaginationControls();
        } else {
            displayEmptyState();
        }
    });
    
    // Cargar grabaciones
    await loadRecordings();
    
    // Actualizar disponibilidad del chat después de cargar grabaciones
    updateChatAvailability();
}

// ====================================================================
// DOCUMENT DOWNLOAD FUNCTIONALITY FOR RECORDINGS PAGE
// ====================================================================

/**
 * Download document in specified format
 */
async function downloadDocumentRecordings(type, format, id) {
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
        
        showRecordingsDownloadLoading(true);
        
        const response = await fetch(url);
        
        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(errorData.error || 'Failed to download document');
        }
        
        const contentDisposition = response.headers.get('Content-Disposition');
        let filename = `document.${format}`;
        if (contentDisposition) {
            const filenameMatch = contentDisposition.match(/filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/);
            if (filenameMatch && filenameMatch[1]) {
                filename = filenameMatch[1].replace(/['"]/g, '');
            }
        }
        
        const blob = await response.blob();
        const downloadUrl = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = downloadUrl;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(downloadUrl);
        a.remove();
        
        showRecordingsDownloadLoading(false);
        
    } catch (error) {
        console.error('Error downloading document:', error);
        showRecordingsDownloadLoading(false);
        alert(`Error downloading document: ${error.message}`);
    }
}

/**
 * Convert raw markdown content to specified format
 */
async function convertAndDownloadRecordings(markdownContent, format, filename = 'document') {
    try {
        const apiBaseUrl = API_CONFIG.BASE_URL;
        
        if (!markdownContent || markdownContent.trim() === '') {
            throw new Error('No content available to download');
        }
        
        showRecordingsDownloadLoading(true);
        
        const response = await fetch(`${apiBaseUrl}/api/documents/convert`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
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
        
        showRecordingsDownloadLoading(false);
        
    } catch (error) {
        console.error('Error converting document:', error);
        showRecordingsDownloadLoading(false);
        alert(`Error converting document: ${error.message}`);
    }
}

/**
 * Show/hide loading indicator for downloads
 */
function showRecordingsDownloadLoading(show) {
    let indicator = document.getElementById('recordingsDownloadLoading');
    
    if (show) {
        if (!indicator) {
            indicator = document.createElement('div');
            indicator.id = 'recordingsDownloadLoading';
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
 */
function createRecordingsDownloadButton(type, id, contentForDirectDownload = null) {
    const buttonId = `rec-download-btn-${type}-${id || 'temp'}-${Date.now()}`;
    const dropdownId = `rec-download-dropdown-${type}-${id || 'temp'}-${Date.now()}`;
    
    return `
        <div class="download-btn-container" style="position: relative; display: inline-block;">
            <button class="btn btn-download btn-sm" id="${buttonId}" title="Download ${type}">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
                    <polyline points="7 10 12 15 17 10"/>
                    <line x1="12" y1="15" x2="12" y2="3"/>
                </svg>
                <span>Download</span>
                <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="margin-left: 2px;">
                    <polyline points="6 9 12 15 18 9"/>
                </svg>
            </button>
            <div class="download-dropdown hidden" id="${dropdownId}">
                <button class="download-option" data-format="docx" data-type="${type}" data-id="${id || ''}" ${contentForDirectDownload ? `data-content="${encodeURIComponent(contentForDirectDownload)}"` : ''}>
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
                        <polyline points="14 2 14 8 20 8"/>
                    </svg>
                    <span>Word (.docx)</span>
                </button>
                <button class="download-option" data-format="pdf" data-type="${type}" data-id="${id || ''}" ${contentForDirectDownload ? `data-content="${encodeURIComponent(contentForDirectDownload)}"` : ''}>
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
                        <polyline points="14 2 14 8 20 8"/>
                        <line x1="16" y1="13" x2="8" y2="13"/>
                        <line x1="16" y1="17" x2="8" y2="17"/>
                    </svg>
                    <span>PDF (.pdf)</span>
                </button>
                <button class="download-option" data-format="txt" data-type="${type}" data-id="${id || ''}" ${contentForDirectDownload ? `data-content="${encodeURIComponent(contentForDirectDownload)}"` : ''}>
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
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
function initializeRecordingsDownloadButtons(container) {
    container.querySelectorAll('.btn-download').forEach(btn => {
        btn.addEventListener('click', (e) => {
            e.stopPropagation();
            const dropdownId = btn.id.replace('rec-download-btn-', 'rec-download-dropdown-');
            const dropdown = document.getElementById(dropdownId);
            
            document.querySelectorAll('.download-dropdown').forEach(dd => {
                if (dd.id !== dropdownId) dd.classList.add('hidden');
            });
            
            if (dropdown) dropdown.classList.toggle('hidden');
        });
    });
    
    container.querySelectorAll('.download-option').forEach(option => {
        option.addEventListener('click', async (e) => {
            e.stopPropagation();
            const format = option.dataset.format;
            const type = option.dataset.type;
            const id = option.dataset.id;
            const encodedContent = option.dataset.content;
            
            option.closest('.download-dropdown').classList.add('hidden');
            
            if (encodedContent) {
                const content = decodeURIComponent(encodedContent);
                await convertAndDownloadRecordings(content, format, `${type}_document`);
            } else if (id) {
                await downloadDocumentRecordings(type, format, id);
            }
        });
    });
}

// Close dropdowns when clicking outside (for recordings page)
document.addEventListener('click', () => {
    document.querySelectorAll('.download-dropdown').forEach(dd => {
        dd.classList.add('hidden');
    });
});

// Hacer funciones globales para uso en HTML
window.viewRecordingDetails = viewRecordingDetails;
window.downloadRecording = downloadRecording;
window.confirmDeleteRecording = confirmDeleteRecording;
window.openRenameRecordingModal = openRenameRecordingModal;
window.downloadDocumentRecordings = downloadDocumentRecordings;
window.convertAndDownloadRecordings = convertAndDownloadRecordings;
window.createRecordingsDownloadButton = createRecordingsDownloadButton;
window.initializeRecordingsDownloadButtons = initializeRecordingsDownloadButtons;

// Iniciar cuando el DOM esté listo
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initRecordingsPage);
} else {
    initRecordingsPage();
}