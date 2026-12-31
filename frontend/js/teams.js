/* TEAMS MANAGEMENT SCRIPT */

const TeamsState = {
    records: [],
    sessionUser: null,
    isEditing: false,
    editingTeam: null,
    pendingStatusChange: null,
    currentTeamForMembers: null,
    isLoading: false,
    showInactive: false,
    isAdmin: false,
    isSupervisor: false,
    availableSupervisors: [],
    selectedSupervisors: [],
    supervisorSearchTimeout: null,
    availableMembers: [],
    selectedMembers: [],
    membersSearchTimeout: null
};

const TeamsDOM = {
    tableContainer: document.getElementById('teamsTableContainer'),
    loadingPlaceholder: document.getElementById('loadingPlaceholder'),
    createTeamBtn: document.getElementById('createTeamBtn'),
    toggleInactiveBtn: document.getElementById('toggleInactiveBtn'),
    teamModal: document.getElementById('teamModal'),
    teamModalTitle: document.getElementById('teamModalTitle'),
    closeTeamModalBtn: document.getElementById('closeTeamModalBtn'),
    cancelTeamBtn: document.getElementById('cancelTeamBtn'),
    saveTeamBtn: document.getElementById('saveTeamBtn'),
    teamForm: document.getElementById('teamForm'),
    teamName: document.getElementById('teamName'),
    teamDescription: document.getElementById('teamDescription'),
    supervisorsList: document.getElementById('supervisorsList'),
    supervisorSearch: document.getElementById('supervisorSearch'),
    supervisorSuggestions: document.getElementById('supervisorSuggestions'),
    teamMembersList: document.getElementById('teamMembersList'),
    teamMembersSearch: document.getElementById('teamMembersSearch'),
    teamMembersSuggestions: document.getElementById('teamMembersSuggestions'),
    teamParent: document.getElementById('teamParent'),
    teamStatus: document.getElementById('teamStatus'),
    teamStatusGroup: document.getElementById('teamStatusGroup'),
    membersModal: document.getElementById('membersModal'),
    closeMembersModalBtn: document.getElementById('closeMembersModalBtn'),
    closeMembersBtn: document.getElementById('closeMembersBtn'),
    membersModalTitle: document.getElementById('membersModalTitle'),
    membersTeamName: document.getElementById('membersTeamName'),
    membersTableContainer: document.getElementById('membersTableContainer'),
    addMemberBtn: document.getElementById('addMemberBtn'),
    addMemberModal: document.getElementById('addMemberModal'),
    closeAddMemberModalBtn: document.getElementById('closeAddMemberModalBtn'),
    cancelAddMemberBtn: document.getElementById('cancelAddMemberBtn'),
    saveAddMemberBtn: document.getElementById('saveAddMemberBtn'),
    memberUserContainer: document.getElementById('memberUserContainer'),
    memberUserCounter: document.getElementById('memberUserCounter'),
    memberUserSearch: document.getElementById('memberUserSearch'),
    statusModal: document.getElementById('teamStatusModal'),
    closeStatusModalBtn: document.getElementById('closeTeamStatusModalBtn'),
    cancelStatusModalBtn: document.getElementById('cancelTeamStatusBtn'),
    confirmStatusModalBtn: document.getElementById('confirmTeamStatusBtn'),
    statusModalTitle: document.getElementById('teamStatusModalTitle'),
    statusModalMessage: document.getElementById('teamStatusModalMessage'),
    statusModalName: document.getElementById('teamStatusTargetName'),
    errorModal: document.getElementById('errorModal'),
    errorMessage: document.getElementById('errorMessage'),
    closeErrorModalBtn: document.getElementById('closeErrorModalBtn'),
    closeErrorBtn: document.getElementById('closeErrorBtn')
};

document.addEventListener('DOMContentLoaded', () => {
    if (!TeamsDOM.tableContainer) {
        return;
    }
    if (!initializeTeamsPage()) {
        return;
    }
    
    // Iniciar renovacion automatica de token para evitar expiracion de sesion
    if (typeof SessionManager !== 'undefined' && SessionManager.startTokenRefresh) {
        SessionManager.startTokenRefresh();
    }
    
    attachTeamEventListeners();
    updateToggleInactiveButton();
    loadTeams();
});

window.addEventListener('languageChanged', () => {
    updateToggleInactiveButton();
    if (TeamsState.records && TeamsState.records.length > 0) {
        renderTeamsTable(TeamsState.records);
    } else {
        renderTeamsEmptyState();
    }
});

function initializeTeamsPage() {
    // Usar SessionManager si está disponible (de api.js)
    let user = null;
    
    if (typeof SessionManager !== 'undefined') {
        if (!SessionManager.isAuthenticated()) {
            SessionManager.clearSession();
            return false;
        }
        user = SessionManager.getUser();
        if (!user) {
            SessionManager.clearSession('Invalid session data');
            return false;
        }
    } else {
        // Fallback al método tradicional
        const storedUser = localStorage.getItem('user');
        if (!storedUser) {
            window.location.href = './login.html';
            return false;
        }
        user = JSON.parse(storedUser);
    }
    
    TeamsState.sessionUser = user;
    TeamsState.isAdmin = user.role === 0;
    TeamsState.isSupervisor = user.role === 1;
    
    // Administradores y supervisores pueden crear equipos
    if (!TeamsState.isAdmin && !TeamsState.isSupervisor && TeamsDOM.createTeamBtn) {
        TeamsDOM.createTeamBtn.style.display = 'none';
    }
    
    // Solo administradores pueden ver equipos inactivos
    if (!TeamsState.isAdmin && TeamsDOM.toggleInactiveBtn) {
        TeamsDOM.toggleInactiveBtn.style.display = 'none';
    }
    
    return true;
}

function attachTeamEventListeners() {
    if (TeamsDOM.createTeamBtn) {
        TeamsDOM.createTeamBtn.addEventListener('click', openCreateTeamModal);
    }
    if (TeamsDOM.toggleInactiveBtn) {
        TeamsDOM.toggleInactiveBtn.addEventListener('click', toggleInactiveFilter);
    }
    if (TeamsDOM.closeTeamModalBtn) {
        TeamsDOM.closeTeamModalBtn.addEventListener('click', closeTeamModal);
    }
    if (TeamsDOM.cancelTeamBtn) {
        TeamsDOM.cancelTeamBtn.addEventListener('click', closeTeamModal);
    }
    if (TeamsDOM.saveTeamBtn) {
        TeamsDOM.saveTeamBtn.addEventListener('click', saveTeam);
    }
    if (TeamsDOM.closeMembersModalBtn) {
        TeamsDOM.closeMembersModalBtn.addEventListener('click', closeMembersModal);
    }
    if (TeamsDOM.closeMembersBtn) {
        TeamsDOM.closeMembersBtn.addEventListener('click', closeMembersModal);
    }
    if (TeamsDOM.addMemberBtn) {
        TeamsDOM.addMemberBtn.addEventListener('click', openAddMemberModal);
    }
    if (TeamsDOM.closeAddMemberModalBtn) {
        TeamsDOM.closeAddMemberModalBtn.addEventListener('click', closeAddMemberModal);
    }
    if (TeamsDOM.cancelAddMemberBtn) {
        TeamsDOM.cancelAddMemberBtn.addEventListener('click', closeAddMemberModal);
    }
    if (TeamsDOM.saveAddMemberBtn) {
        TeamsDOM.saveAddMemberBtn.addEventListener('click', saveAddMember);
    }
    if (TeamsDOM.closeStatusModalBtn) {
        TeamsDOM.closeStatusModalBtn.addEventListener('click', closeStatusModal);
    }
    if (TeamsDOM.cancelStatusModalBtn) {
        TeamsDOM.cancelStatusModalBtn.addEventListener('click', closeStatusModal);
    }
    if (TeamsDOM.confirmStatusModalBtn) {
        TeamsDOM.confirmStatusModalBtn.addEventListener('click', confirmStatusChange);
    }
    if (TeamsDOM.closeErrorModalBtn) {
        TeamsDOM.closeErrorModalBtn.addEventListener('click', () => TeamsDOM.errorModal.classList.add('hidden'));
    }
    if (TeamsDOM.closeErrorBtn) {
        TeamsDOM.closeErrorBtn.addEventListener('click', () => TeamsDOM.errorModal.classList.add('hidden'));
    }
}

async function loadTeams() {
    try {
        TeamsState.isLoading = true;
        toggleTeamsLoading(true);

        const params = new URLSearchParams();

        if (TeamsState.showInactive) {
            params.append('only_inactive', 'true');
        } else {
            params.append('include_inactive', 'false');
        }

        const response = await apiFetch(`/api/teams?${params.toString()}`);
        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to load teams');
        }

        TeamsState.records = data.teams || [];
        
        // Ordenar equipos alfabéticamente por nombre
        TeamsState.records.sort((a, b) => {
            const nameA = (a.name || '').toLowerCase();
            const nameB = (b.name || '').toLowerCase();
            return nameA.localeCompare(nameB);
        });
        
        TeamsState.isLoading = false;
        toggleTeamsLoading(false);
        
        renderTeamsTable(TeamsState.records);
    } catch (error) {
        console.error('Error loading teams:', error);
        TeamsState.isLoading = false;
        toggleTeamsLoading(false);
        showError(error.message || 'Unable to load teams');
        renderTeamsEmptyState();
    }
}

function toggleTeamsLoading(isLoading) {
    if (TeamsDOM.loadingPlaceholder) {
        TeamsDOM.loadingPlaceholder.style.display = isLoading ? 'block' : 'none';
    }
    if (TeamsDOM.tableContainer) {
        if (isLoading) {
            TeamsDOM.tableContainer.style.display = 'none';
        } else {
            TeamsDOM.tableContainer.style.display = 'block';
        }
    }
}

function toggleInactiveFilter() {
    TeamsState.showInactive = !TeamsState.showInactive;
    updateToggleInactiveButton();
    loadTeams();
}

function updateToggleInactiveButton() {
    if (!TeamsDOM.toggleInactiveBtn) return;
    const label = TeamsState.showInactive ? 'Show Active' : 'Show Inactive';
    const span = TeamsDOM.toggleInactiveBtn.querySelector('span');
    if (span) {
        span.textContent = label;
    } else {
        TeamsDOM.toggleInactiveBtn.textContent = label;
    }
}

function renderTeamsTable(teams) {
    if (!TeamsDOM.tableContainer) return;
    if (!teams || teams.length === 0) {
        renderTeamsEmptyState();
        return;
    }

    const currentUserId = TeamsState.sessionUser?.id;
    
    const rows = teams.map(team => {
        // Formato para múltiples supervisores
        let supervisorDisplay = '';
        if (team.supervisor_names && Array.isArray(team.supervisor_names)) {
            supervisorDisplay = team.supervisor_names.join(', ');
        } else if (team.first_name && team.last_name) {
            supervisorDisplay = `${team.first_name} ${team.last_name}`;
        } else if (team.email) {
            supervisorDisplay = team.email;
        } else {
            supervisorDisplay = '-';
        }
        
        // Verificar si el usuario puede editar este equipo
        // Admin puede editar todos, Supervisor solo los suyos
        const isTeamSupervisor = (
            (team.supervisor_id && team.supervisor_id === currentUserId) ||
            (team.supervisor_ids && Array.isArray(team.supervisor_ids) && team.supervisor_ids.includes(currentUserId))
        );
        const showActions = TeamsState.isAdmin || (TeamsState.isSupervisor && isTeamSupervisor);
        
        const statusClass = team.status ? 'status-active' : 'status-inactive';
        const statusLabel = team.status ? 'Active' : 'Inactive';
        const createdAt = formatDate(team.created_at);
        const parentTeamName = team.parent_team_name || '-';

        return `
            <tr class="${team.status ? '' : 'inactive'}">
                <td>
                    <strong>${escapeHtml(team.name)}</strong>
                    ${team.description ? `<div style="font-size: 0.85rem; color: var(--text-muted, #7f8ea3);">${escapeHtml(team.description)}</div>` : ''}
                </td>
                <td>${escapeHtml(supervisorDisplay)}</td>
                <td>${escapeHtml(parentTeamName)}</td>
                <td>${createdAt}</td>
                <td>
                    <span class="status-badge ${statusClass}">
                        ${statusLabel}
                    </span>
                </td>
                <td>
                    <div class="action-buttons">
                        <button class="btn-icon btn-icon-primary" onclick="viewTeamMembers(${team.id})" title="View members">
                            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path>
                                <circle cx="9" cy="7" r="4"></circle>
                                <path d="M23 21v-2a4 4 0 0 0-3-3.87"></path>
                                <path d="M16 3.13a4 4 0 0 1 0 7.75"></path>
                            </svg>
                        </button>
                        ${showActions ? `
                        <button class="btn-icon btn-icon-primary" onclick="editTeam(${team.id})" title="Edit team">
                            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"></path>
                                <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"></path>
                            </svg>
                        </button>
                        ${renderStatusActionButton(team)}` : ''}
                    </div>
                </td>
            </tr>
        `;
    }).join('');

    TeamsDOM.tableContainer.innerHTML = `
        <table class="agents-table">
            <thead>
                <tr>
                    <th>Team</th>
                    <th>Supervisors</th>
                    <th>Parent Team</th>
                    <th>Created</th>
                    <th>Status</th>
                    <th>Actions</th>
                </tr>
            </thead>
            <tbody>${rows}</tbody>
        </table>
    `;
}

function renderStatusActionButton(team) {
    if (team.status) {
        return `
            <button class="btn-icon btn-icon-danger" onclick="openStatusModal(${team.id}, false)" title="Deactivate team">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <polyline points="3 6 5 6 21 6"></polyline>
                    <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                </svg>
            </button>
        `;
    }
    return `
        <button class="btn-icon btn-icon-primary" onclick="openStatusModal(${team.id}, true)" title="Activate team">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <line x1="12" y1="5" x2="12" y2="19"></line>
                <line x1="5" y1="12" x2="19" y2="12"></line>
            </svg>
        </button>
    `;
}

function renderTeamsEmptyState() {
    if (!TeamsDOM.tableContainer) return;
    if (TeamsState.isLoading) return;
    
    const titleKey = TeamsState.showInactive ? 'No Inactive Teams' : 'No Teams Found';
    const descriptionKey = TeamsState.showInactive ? 'There are no inactive teams at the moment' : 'Start by creating your first team';
    
    TeamsDOM.tableContainer.innerHTML = `
        <div class="empty-state">
            <svg width="80" height="80" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path>
                <circle cx="9" cy="7" r="4"></circle>
                <path d="M23 21v-2a4 4 0 0 0-3-3.87"></path>
                <path d="M16 3.13a4 4 0 0 1 0 7.75"></path>
            </svg>
            <h3>${titleKey}</h3>
            <p>${descriptionKey}</p>
        </div>
    `;
    TeamsDOM.tableContainer.style.display = 'block';
}

async function openCreateTeamModal() {
    if (!TeamsState.isAdmin && !TeamsState.isSupervisor) {
        showError('Only administrators and supervisors can create teams');
        return;
    }
    
    TeamsState.isEditing = false;
    TeamsState.editingTeam = null;
    TeamsDOM.teamForm.reset();
    TeamsDOM.teamStatus.value = 'true';
    
    // Ocultar campo de status para supervisores
    if (TeamsDOM.teamStatusGroup) {
        TeamsDOM.teamStatusGroup.style.display = TeamsState.isAdmin ? 'block' : 'none';
    }

    // Cargar supervisores, usuarios disponibles y equipos padre
    await loadSupervisors([]);
    await loadAvailableMembersForModal([]);
    await loadParentTeams();

    TeamsDOM.teamModalTitle.textContent = 'Create Team';
    TeamsDOM.teamModal.classList.remove('hidden');
}

async function editTeam(teamId) {
    if (!TeamsState.isAdmin && !TeamsState.isSupervisor) {
        showError('Only administrators and supervisors can edit teams');
        return;
    }
    
    const team = TeamsState.records.find(t => t.id === teamId);
    if (!team) {
        showError('Team not found');
        return;
    }

    TeamsState.isEditing = true;
    TeamsState.editingTeam = team;
    
    // Obtener supervisores actuales del equipo
    let supervisorIds = [];
    try {
        const response = await apiFetch(`/api/teams/${teamId}/supervisors`);
        const data = await response.json();
        
        if (response.ok && data.success) {
            supervisorIds = data.supervisors.map(s => s.user_id);
        } else {
            // Fallback al supervisor_id antiguo si el endpoint no existe aún
            supervisorIds = team.supervisor_id ? [team.supervisor_id] : [];
        }
    } catch (error) {
        console.warn('Could not load team supervisors, using fallback:', error);
        supervisorIds = team.supervisor_id ? [team.supervisor_id] : [];
    }
    
    // Obtener miembros actuales del equipo
    let currentMemberIds = [];
    try {
        const response = await apiFetch(`/api/teams/${teamId}/members`);
        const data = await response.json();
        
        if (response.ok && data.success) {
            currentMemberIds = (data.members || []).map(m => m.user_id);
        }
    } catch (error) {
        console.warn('Could not load team members:', error);
    }
    
    // Cargar supervisores, usuarios disponibles y equipos padre
    await loadSupervisors(supervisorIds);
    await loadAvailableMembersForModal(currentMemberIds);
    await loadParentTeams(teamId); // Excluir el equipo actual de la lista
    
    TeamsDOM.teamName.value = team.name || '';
    TeamsDOM.teamDescription.value = team.description || '';
    TeamsDOM.teamParent.value = team.parent_team_id || '';
    TeamsDOM.teamStatus.value = team.status ? 'true' : 'false';
    
    // Ocultar campo de status para supervisores
    if (TeamsDOM.teamStatusGroup) {
        TeamsDOM.teamStatusGroup.style.display = TeamsState.isAdmin ? 'block' : 'none';
    }

    TeamsDOM.teamModalTitle.textContent = 'Edit Team';
    TeamsDOM.teamModal.classList.remove('hidden');
}

window.editTeam = editTeam;

function closeTeamModal() {
    TeamsDOM.teamModal.classList.add('hidden');
    TeamsDOM.teamForm.reset();
    TeamsState.isEditing = false;
    TeamsState.editingTeam = null;
    
    // Limpiar búsqueda y selección de supervisores
    if (TeamsDOM.supervisorSearch) {
        TeamsDOM.supervisorSearch.value = '';
    }
    if (TeamsDOM.supervisorsList) {
        TeamsDOM.supervisorsList.innerHTML = '';
    }
    if (TeamsDOM.supervisorSuggestions) {
        TeamsDOM.supervisorSuggestions.classList.add('hidden');
        TeamsDOM.supervisorSuggestions.innerHTML = '';
    }
    TeamsState.selectedSupervisors = [];
    TeamsState.availableSupervisors = [];
    
    // Limpiar búsqueda y selección de miembros
    if (TeamsDOM.teamMembersSearch) {
        TeamsDOM.teamMembersSearch.value = '';
    }
    if (TeamsDOM.teamMembersList) {
        TeamsDOM.teamMembersList.innerHTML = '';
    }
    if (TeamsDOM.teamMembersSuggestions) {
        TeamsDOM.teamMembersSuggestions.classList.add('hidden');
        TeamsDOM.teamMembersSuggestions.innerHTML = '';
    }
    TeamsState.selectedMembers = [];
    TeamsState.availableMembers = [];
    
    // Remover event listeners de click fuera
    document.removeEventListener('click', handleSupervisorClickOutside);
    document.removeEventListener('click', handleMembersClickOutside);
}

async function saveTeam() {
    if (!TeamsState.isAdmin && !TeamsState.isSupervisor) {
        showError('Only administrators and supervisors can save teams');
        return;
    }
    
    if (!TeamsDOM.teamForm.checkValidity()) {
        TeamsDOM.teamForm.reportValidity();
        return;
    }

    // Validar que al menos un supervisor esté seleccionado
    const selectedSupervisorIds = TeamsState.selectedSupervisors.map(s => s.id);
    
    if (selectedSupervisorIds.length === 0) {
        showError('Please select at least one supervisor for this team');
        return;
    }

    // Obtener miembros seleccionados
    const selectedMemberIds = TeamsState.selectedMembers.map(m => m.id);

    const payload = {
        name: TeamsDOM.teamName.value.trim(),
        description: TeamsDOM.teamDescription.value.trim(),
        supervisor_ids: selectedSupervisorIds,
        supervisor_id: selectedSupervisorIds[0], // Primary supervisor (for backward compatibility)
        parent_team_id: TeamsDOM.teamParent.value ? parseInt(TeamsDOM.teamParent.value) : null,
        status: TeamsDOM.teamStatus.value === 'true',
        member_ids: selectedMemberIds
    };

    TeamsDOM.saveTeamBtn.disabled = true;
    TeamsDOM.saveTeamBtn.textContent = TeamsState.isEditing ? 'Saving...' : 'Creating...';

    try {
        const url = TeamsState.isEditing ? `/api/teams/${TeamsState.editingTeam.id}` : '/api/teams';
        const method = TeamsState.isEditing ? 'PUT' : 'POST';

        const response = await apiFetch(url, {
            method,
            body: JSON.stringify(payload)
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to save team');
        }

        const successMessage = TeamsState.isEditing ? 'Team updated successfully' : 'Team created successfully';
        closeTeamModal();
        showSuccessMessage(successMessage);
        loadTeams();
    } catch (error) {
        console.error('Error saving team:', error);
        showError(error.message || 'Failed to save team');
    } finally {
        TeamsDOM.saveTeamBtn.disabled = false;
        TeamsDOM.saveTeamBtn.textContent = 'Save Team';
    }
}

async function loadSupervisors(selectedSupervisorIds = []) {
    try {
        const response = await apiFetch('/api/teams/supervisors');
        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to load supervisors');
        }

        const supervisors = data.supervisors || [];
        
        // Ordenar supervisores alfabéticamente
        supervisors.sort((a, b) => {
            const nameA = `${a.first_name} ${a.last_name}`.toLowerCase();
            const nameB = `${b.first_name} ${b.last_name}`.toLowerCase();
            return nameA.localeCompare(nameB);
        });
        
        // Guardar supervisores disponibles
        TeamsState.availableSupervisors = supervisors;
        
        // Separar supervisores seleccionados y renderizar chips
        TeamsState.selectedSupervisors = supervisors.filter(s => selectedSupervisorIds.includes(s.id));
        renderSupervisorChips();
        
        // Configurar el input de búsqueda
        setupSupervisorSearch();
    } catch (error) {
        console.error('Error loading supervisors:', error);
        showError('Failed to load supervisors');
    }
}

async function loadParentTeams(excludeTeamId = null) {
    try {
        const params = new URLSearchParams();
        
        if (excludeTeamId) {
            params.append('exclude_id', excludeTeamId);
        }
        
        const queryString = params.toString();
        const url = queryString ? `/api/teams/parent-teams?${queryString}` : '/api/teams/parent-teams';
        const response = await apiFetch(url);
        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to load parent teams');
        }

        TeamsDOM.teamParent.innerHTML = `<option value="">None (Root team)</option>`;
        
        const teams = data.teams || [];
        
        // Ordenar equipos padre alfabéticamente
        teams.sort((a, b) => {
            const nameA = (a.name || '').toLowerCase();
            const nameB = (b.name || '').toLowerCase();
            return nameA.localeCompare(nameB);
        });
        
        teams.forEach(team => {
            const option = document.createElement('option');
            option.value = team.id;
            option.textContent = team.name;
            TeamsDOM.teamParent.appendChild(option);
        });
    } catch (error) {
        console.error('Error loading parent teams:', error);
        showError('Failed to load parent teams');
    }
}

function setupSupervisorSearch() {
    if (!TeamsDOM.supervisorSearch) return;
    
    TeamsDOM.supervisorSearch.value = '';
    
    // Remover event listeners anteriores clonando el elemento
    const newSearch = TeamsDOM.supervisorSearch.cloneNode(true);
    TeamsDOM.supervisorSearch.parentNode.replaceChild(newSearch, TeamsDOM.supervisorSearch);
    TeamsDOM.supervisorSearch = newSearch;
    
    // Event listener para input
    TeamsDOM.supervisorSearch.addEventListener('input', handleSupervisorInput);
    
    // Event listener para tecla Enter
    TeamsDOM.supervisorSearch.addEventListener('keydown', handleSupervisorKeyDown);
    
    // Event listener para focus (mostrar sugerencias al enfocar)
    TeamsDOM.supervisorSearch.addEventListener('focus', function() {
        if (!this.value.trim()) {
            showSupervisorSuggestions(getAvailableSupervisors());
        }
    });
    
    // Cerrar sugerencias al hacer clic fuera
    document.addEventListener('click', handleSupervisorClickOutside);
}

function handleSupervisorInput() {
    if (!TeamsDOM.supervisorSearch) return;
    
    const searchText = TeamsDOM.supervisorSearch.value.trim();
    
    // Limpiar timeout previo
    if (TeamsState.supervisorSearchTimeout) {
        clearTimeout(TeamsState.supervisorSearchTimeout);
    }
    
    // Esperar 200ms después de que el usuario deje de escribir
    TeamsState.supervisorSearchTimeout = setTimeout(() => {
        const matches = searchSupervisors(searchText);
        showSupervisorSuggestions(matches);
    }, 200);
}

function handleSupervisorKeyDown(e) {
    if (e.key === 'Enter') {
        e.preventDefault();
        
        const searchText = TeamsDOM.supervisorSearch.value.trim();
        
        if (searchText.length >= 1) {
            const matches = searchSupervisors(searchText);
            
            if (matches.length > 0) {
                // Agregar el primer match
                addSupervisor(matches[0]);
            }
        }
    } else if (e.key === 'Escape') {
        hideSupervisorSuggestions();
    }
}

function handleSupervisorClickOutside(e) {
    if (!e.target.closest('.participants-input-wrapper') && !e.target.closest('.participants-list')) {
        hideSupervisorSuggestions();
    }
}

function getAvailableSupervisors() {
    // Retorna supervisores que no han sido seleccionados
    const selectedIds = TeamsState.selectedSupervisors.map(s => s.id);
    return TeamsState.availableSupervisors.filter(s => !selectedIds.includes(s.id));
}

function searchSupervisors(searchText) {
    const available = getAvailableSupervisors();
    
    if (!searchText || searchText.length < 1) {
        return available;
    }
    
    const search = searchText.toLowerCase();
    
    return available.filter(supervisor => {
        const fullName = `${supervisor.first_name} ${supervisor.last_name}`.toLowerCase();
        const email = (supervisor.email || '').toLowerCase();
        
        return fullName.includes(search) || email.includes(search);
    });
}

function showSupervisorSuggestions(matches) {
    if (!TeamsDOM.supervisorSuggestions) return;
    
    TeamsDOM.supervisorSuggestions.innerHTML = '';
    
    if (matches.length === 0) {
        const noResults = document.createElement('div');
        noResults.className = 'suggestion-item';
        noResults.style.cssText = 'color: var(--text-muted); cursor: default;';
        noResults.innerHTML = `
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <circle cx="12" cy="12" r="10"></circle>
                <line x1="15" y1="9" x2="9" y2="15"></line>
                <line x1="9" y1="9" x2="15" y2="15"></line>
            </svg>
            <div class="suggestion-info">
                <div class="suggestion-name">No supervisors found</div>
            </div>
        `;
        TeamsDOM.supervisorSuggestions.appendChild(noResults);
    } else {
        matches.forEach(supervisor => {
            const item = document.createElement('div');
            item.className = 'suggestion-item';
            item.innerHTML = `
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                    <circle cx="12" cy="7" r="4"></circle>
                </svg>
                <div class="suggestion-info">
                    <div class="suggestion-name">${escapeHtml(supervisor.first_name)} ${escapeHtml(supervisor.last_name)}</div>
                    <div class="suggestion-email">${escapeHtml(supervisor.email)}</div>
                </div>
            `;
            item.onclick = () => addSupervisor(supervisor);
            TeamsDOM.supervisorSuggestions.appendChild(item);
        });
    }
    
    TeamsDOM.supervisorSuggestions.classList.remove('hidden');
}

function hideSupervisorSuggestions() {
    if (TeamsDOM.supervisorSuggestions) {
        TeamsDOM.supervisorSuggestions.classList.add('hidden');
    }
}

function addSupervisor(supervisor) {
    // Verificar que no esté ya agregado
    if (TeamsState.selectedSupervisors.some(s => s.id === supervisor.id)) {
        return;
    }
    
    TeamsState.selectedSupervisors.push(supervisor);
    renderSupervisorChips();
    
    if (TeamsDOM.supervisorSearch) {
        TeamsDOM.supervisorSearch.value = '';
    }
    
    hideSupervisorSuggestions();
}

function removeSupervisor(supervisorId) {
    TeamsState.selectedSupervisors = TeamsState.selectedSupervisors.filter(s => s.id !== supervisorId);
    renderSupervisorChips();
}

function renderSupervisorChips() {
    if (!TeamsDOM.supervisorsList) return;
    
    TeamsDOM.supervisorsList.innerHTML = '';
    
    TeamsState.selectedSupervisors.forEach(supervisor => {
        const chip = document.createElement('div');
        chip.className = 'participant-chip';
        chip.innerHTML = `
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                <circle cx="12" cy="7" r="4"></circle>
            </svg>
            <span>${escapeHtml(supervisor.first_name)} ${escapeHtml(supervisor.last_name)}</span>
            <button class="chip-remove" type="button" title="Remove supervisor">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <line x1="18" y1="6" x2="6" y2="18"></line>
                    <line x1="6" y1="6" x2="18" y2="18"></line>
                </svg>
            </button>
        `;
        
        const removeBtn = chip.querySelector('.chip-remove');
        removeBtn.onclick = () => removeSupervisor(supervisor.id);
        
        TeamsDOM.supervisorsList.appendChild(chip);
    });
}

// ==================== TEAM MEMBERS SELECTION (MODAL) ====================

async function loadAvailableMembersForModal(selectedMemberIds = []) {
    try {
        // Usar el nuevo endpoint que permite acceso a admins y supervisores
        const response = await apiFetch('/api/teams/available-members');
        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to load users');
        }

        const users = data.users || [];
        
        // Ordenar usuarios alfabéticamente
        users.sort((a, b) => {
            const nameA = `${a.first_name} ${a.last_name}`.toLowerCase();
            const nameB = `${b.first_name} ${b.last_name}`.toLowerCase();
            return nameA.localeCompare(nameB);
        });
        
        // Guardar usuarios disponibles
        TeamsState.availableMembers = users;
        
        // Separar miembros seleccionados y renderizar chips
        TeamsState.selectedMembers = users.filter(u => selectedMemberIds.includes(u.id));
        renderMemberChips();
        
        // Configurar el input de búsqueda
        setupMembersSearch();
    } catch (error) {
        console.error('Error loading users:', error);
        // Si hay error de permisos, ocultar el campo silenciosamente
        const membersFormGroup = TeamsDOM.teamMembersList?.closest('.form-group');
        if (membersFormGroup) {
            membersFormGroup.style.display = 'none';
        }
    }
}

function setupMembersSearch() {
    if (!TeamsDOM.teamMembersSearch) return;
    
    TeamsDOM.teamMembersSearch.value = '';
    
    // Remover event listeners anteriores clonando el elemento
    const newSearch = TeamsDOM.teamMembersSearch.cloneNode(true);
    TeamsDOM.teamMembersSearch.parentNode.replaceChild(newSearch, TeamsDOM.teamMembersSearch);
    TeamsDOM.teamMembersSearch = newSearch;
    
    // Event listener para input
    TeamsDOM.teamMembersSearch.addEventListener('input', handleMembersInput);
    
    // Event listener para tecla Enter
    TeamsDOM.teamMembersSearch.addEventListener('keydown', handleMembersKeyDown);
    
    // Event listener para focus (mostrar sugerencias al enfocar)
    TeamsDOM.teamMembersSearch.addEventListener('focus', function() {
        if (!this.value.trim()) {
            showMembersSuggestions(getAvailableMembers());
        }
    });
    
    // Cerrar sugerencias al hacer clic fuera
    document.addEventListener('click', handleMembersClickOutside);
}

function handleMembersInput() {
    if (!TeamsDOM.teamMembersSearch) return;
    
    const searchText = TeamsDOM.teamMembersSearch.value.trim();
    
    // Limpiar timeout previo
    if (TeamsState.membersSearchTimeout) {
        clearTimeout(TeamsState.membersSearchTimeout);
    }
    
    // Esperar 200ms después de que el usuario deje de escribir
    TeamsState.membersSearchTimeout = setTimeout(() => {
        const matches = searchMembers(searchText);
        showMembersSuggestions(matches);
    }, 200);
}

function handleMembersKeyDown(e) {
    if (e.key === 'Enter') {
        e.preventDefault();
        
        const searchText = TeamsDOM.teamMembersSearch.value.trim();
        
        if (searchText.length >= 1) {
            const matches = searchMembers(searchText);
            
            if (matches.length > 0) {
                // Agregar el primer match
                addMember(matches[0]);
            }
        }
    } else if (e.key === 'Escape') {
        hideMembersSuggestions();
    }
}

function handleMembersClickOutside(e) {
    // Verificar que no sea el contenedor de supervisores
    const isInSupervisorArea = e.target.closest('#supervisorsList') || 
                               e.target.closest('#supervisorSearch') || 
                               e.target.closest('#supervisorSuggestions');
    
    if (isInSupervisorArea) return;
    
    const isInMembersArea = e.target.closest('#teamMembersList') || 
                            e.target.closest('#teamMembersSearch') || 
                            e.target.closest('#teamMembersSuggestions');
    
    if (!isInMembersArea) {
        hideMembersSuggestions();
    }
}

function getAvailableMembers() {
    // Retorna usuarios que no han sido seleccionados como miembros
    // y que no son supervisores seleccionados
    const selectedMemberIds = TeamsState.selectedMembers.map(m => m.id);
    const selectedSupervisorIds = TeamsState.selectedSupervisors.map(s => s.id);
    
    return TeamsState.availableMembers.filter(u => 
        !selectedMemberIds.includes(u.id) && !selectedSupervisorIds.includes(u.id)
    );
}

function searchMembers(searchText) {
    const available = getAvailableMembers();
    
    if (!searchText || searchText.length < 1) {
        return available;
    }
    
    const search = searchText.toLowerCase();
    
    return available.filter(user => {
        const fullName = `${user.first_name} ${user.last_name}`.toLowerCase();
        const email = (user.email || '').toLowerCase();
        
        return fullName.includes(search) || email.includes(search);
    });
}

function showMembersSuggestions(matches) {
    if (!TeamsDOM.teamMembersSuggestions) return;
    
    TeamsDOM.teamMembersSuggestions.innerHTML = '';
    
    if (matches.length === 0) {
        const noResults = document.createElement('div');
        noResults.className = 'suggestion-item';
        noResults.style.cssText = 'color: var(--text-muted); cursor: default;';
        noResults.innerHTML = `
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <circle cx="12" cy="12" r="10"></circle>
                <line x1="15" y1="9" x2="9" y2="15"></line>
                <line x1="9" y1="9" x2="15" y2="15"></line>
            </svg>
            <div class="suggestion-info">
                <div class="suggestion-name">No users found</div>
            </div>
        `;
        TeamsDOM.teamMembersSuggestions.appendChild(noResults);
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
                    <div class="suggestion-name">${escapeHtml(user.first_name)} ${escapeHtml(user.last_name)}</div>
                    <div class="suggestion-email">${escapeHtml(user.email)}</div>
                </div>
            `;
            item.onclick = () => addMember(user);
            TeamsDOM.teamMembersSuggestions.appendChild(item);
        });
    }
    
    TeamsDOM.teamMembersSuggestions.classList.remove('hidden');
}

function hideMembersSuggestions() {
    if (TeamsDOM.teamMembersSuggestions) {
        TeamsDOM.teamMembersSuggestions.classList.add('hidden');
    }
}

function addMember(user) {
    // Verificar que no esté ya agregado
    if (TeamsState.selectedMembers.some(m => m.id === user.id)) {
        return;
    }
    
    TeamsState.selectedMembers.push(user);
    renderMemberChips();
    
    if (TeamsDOM.teamMembersSearch) {
        TeamsDOM.teamMembersSearch.value = '';
    }
    
    hideMembersSuggestions();
}

function removeMemberFromSelection(userId) {
    TeamsState.selectedMembers = TeamsState.selectedMembers.filter(m => m.id !== userId);
    renderMemberChips();
}

function renderMemberChips() {
    if (!TeamsDOM.teamMembersList) return;
    
    TeamsDOM.teamMembersList.innerHTML = '';
    
    TeamsState.selectedMembers.forEach(user => {
        const chip = document.createElement('div');
        chip.className = 'participant-chip';
        chip.innerHTML = `
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                <circle cx="12" cy="7" r="4"></circle>
            </svg>
            <span>${escapeHtml(user.first_name)} ${escapeHtml(user.last_name)}</span>
            <button class="chip-remove" type="button" title="Remove member">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <line x1="18" y1="6" x2="6" y2="18"></line>
                    <line x1="6" y1="6" x2="18" y2="18"></line>
                </svg>
            </button>
        `;
        
        const removeBtn = chip.querySelector('.chip-remove');
        removeBtn.onclick = () => removeMemberFromSelection(user.id);
        
        TeamsDOM.teamMembersList.appendChild(chip);
    });
}

// ==================== END TEAM MEMBERS SELECTION ====================

async function viewTeamMembers(teamId) {
    const team = TeamsState.records.find(t => t.id === teamId);
    if (!team) {
        showError('Team not found');
        return;
    }

    TeamsState.currentTeamForMembers = team;
    TeamsDOM.membersTeamName.textContent = team.name;
    
    // Mostrar botón de agregar miembro solo para admins y supervisores del equipo
    const currentUserId = TeamsState.sessionUser?.id;
    const isTeamSupervisor = (
        (team.supervisor_id && team.supervisor_id === currentUserId) ||
        (team.supervisor_ids && Array.isArray(team.supervisor_ids) && team.supervisor_ids.includes(currentUserId))
    );
    const canAddMembers = TeamsState.isAdmin || (TeamsState.isSupervisor && isTeamSupervisor);
    if (TeamsDOM.addMemberBtn) {
        TeamsDOM.addMemberBtn.style.display = canAddMembers ? 'flex' : 'none';
    }
    
    TeamsDOM.membersModal.classList.remove('hidden');
    await loadTeamMembers(teamId);
}

window.viewTeamMembers = viewTeamMembers;

async function loadTeamMembers(teamId) {
    try {
        const response = await apiFetch(`/api/teams/${teamId}/members`);
        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to load team members');
        }

        const members = data.members || [];
        const team = TeamsState.currentTeamForMembers;
        
        // Ordenar miembros: primero supervisores, luego alfabéticamente por nombre
        members.sort((a, b) => {
            const aIsSupervisor = a.user_id === team.supervisor_id;
            const bIsSupervisor = b.user_id === team.supervisor_id;
            
            // Si uno es supervisor y el otro no, el supervisor va primero
            if (aIsSupervisor && !bIsSupervisor) return -1;
            if (!aIsSupervisor && bIsSupervisor) return 1;
            
            // Si ambos son supervisores o ambos no lo son, ordenar alfabéticamente
            const nameA = `${a.first_name || ''} ${a.last_name || ''}`.trim().toLowerCase();
            const nameB = `${b.first_name || ''} ${b.last_name || ''}`.trim().toLowerCase();
            return nameA.localeCompare(nameB);
        });

        renderMembersTable(members);
    } catch (error) {
        console.error('Error loading team members:', error);
        showError(error.message || 'Failed to load team members');
        renderMembersEmptyState();
    }
}

function renderMembersTable(members) {
    if (!TeamsDOM.membersTableContainer) return;
    
    if (!members || members.length === 0) {
        renderMembersEmptyState();
        return;
    }

    const team = TeamsState.currentTeamForMembers;
    const currentUserId = TeamsState.sessionUser?.id;
    const isTeamSupervisor = (
        (team.supervisor_id && team.supervisor_id === currentUserId) ||
        (team.supervisor_ids && Array.isArray(team.supervisor_ids) && team.supervisor_ids.includes(currentUserId))
    );
    const canRemoveMembers = TeamsState.isAdmin || (TeamsState.isSupervisor && isTeamSupervisor);
    
    const rows = members.map(member => {
        const fullName = `${member.first_name} ${member.last_name}`;
        const roleLabel = getRoleLabel(member.role);
        const joinedDate = formatDate(member.joined_at);
        // Verificar si el miembro es supervisor (puede ser por supervisor_id o supervisor_ids)
        const isSupervisor = (
            member.user_id === team.supervisor_id ||
            (team.supervisor_ids && Array.isArray(team.supervisor_ids) && team.supervisor_ids.includes(member.user_id))
        );

        return `
            <tr>
                <td>
                    <strong>${escapeHtml(fullName)}</strong>
                    ${isSupervisor ? '<span class="status-badge status-active" style="margin-left: 0.5rem; font-size: 0.75rem;">Supervisor</span>' : ''}
                </td>
                <td>${escapeHtml(member.email)}</td>
                <td>${roleLabel}</td>
                <td>${joinedDate}</td>
                <td>
                    ${canRemoveMembers && !isSupervisor ? `
                    <button class="btn-icon btn-icon-danger" onclick="removeMember(${member.user_id})" title="Remove">
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <polyline points="3 6 5 6 21 6"></polyline>
                            <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                        </svg>
                    </button>
                    ` : '-'}
                </td>
            </tr>
        `;
    }).join('');

    TeamsDOM.membersTableContainer.innerHTML = `
        <table class="agents-table">
            <thead>
                <tr>
                    <th>Name</th>
                    <th>Email</th>
                    <th>Role</th>
                    <th>Joined Date</th>
                    <th>Actions</th>
                </tr>
            </thead>
            <tbody>${rows}</tbody>
        </table>
    `;
}

function renderMembersEmptyState() {
    if (!TeamsDOM.membersTableContainer) return;
    
    TeamsDOM.membersTableContainer.innerHTML = `
        <div class="empty-state">
            <svg width="60" height="60" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path>
                <circle cx="9" cy="7" r="4"></circle>
            </svg>
            <p>This team has no members yet</p>
        </div>
    `;
}

function closeMembersModal() {
    TeamsDOM.membersModal.classList.add('hidden');
    TeamsState.currentTeamForMembers = null;
}

async function openAddMemberModal() {
    await loadAvailableUsers();
    TeamsDOM.addMemberModal.classList.remove('hidden');
}

function closeAddMemberModal() {
    TeamsDOM.addMemberModal.classList.add('hidden');
    if (TeamsDOM.memberUserContainer) {
        // Deseleccionar todos los checkboxes
        const checkboxes = TeamsDOM.memberUserContainer.querySelectorAll('input[type="checkbox"]');
        checkboxes.forEach(checkbox => {
            checkbox.checked = false;
        });
        updateMemberCounter();
    }
    if (TeamsDOM.memberUserSearch) {
        TeamsDOM.memberUserSearch.value = '';
    }
}

async function loadAvailableUsers() {
    try {
        const teamId = TeamsState.currentTeamForMembers.id;
        
        // Obtener todos los usuarios activos
        const usersResponse = await apiFetch('/api/users?include_inactive=false');
        const usersData = await usersResponse.json();

        if (!usersResponse.ok || !usersData.success) {
            throw new Error(usersData.error || 'Failed to load users');
        }

        // Obtener miembros actuales del equipo
        const membersResponse = await apiFetch(`/api/teams/${teamId}/members`);
        const membersData = await membersResponse.json();

        if (!membersResponse.ok || !membersData.success) {
            throw new Error(membersData.error || 'Failed to load team members');
        }

        // Crear un Set con los IDs de usuarios que ya son miembros
        const existingMemberIds = new Set((membersData.members || []).map(m => m.user_id));
        
        // Filtrar usuarios que NO son miembros
        const availableUsers = (usersData.users || []).filter(user => !existingMemberIds.has(user.id));
        
        // Ordenar usuarios disponibles alfabéticamente
        availableUsers.sort((a, b) => {
            const nameA = `${a.first_name || ''} ${a.last_name || ''}`.trim().toLowerCase();
            const nameB = `${b.first_name || ''} ${b.last_name || ''}`.trim().toLowerCase();
            return nameA.localeCompare(nameB);
        });
        
        TeamsDOM.memberUserContainer.innerHTML = '';
        
        if (availableUsers.length === 0) {
            TeamsDOM.memberUserContainer.innerHTML = '<div style="padding: 2rem; text-align: center; color: var(--text-muted);">No hay usuarios disponibles para agregar</div>';
            updateMemberCounter();
            return;
        }
        
        availableUsers.forEach(user => {
            const item = document.createElement('div');
            item.className = 'multiselect-item';
            item.dataset.userName = `${user.first_name} ${user.last_name}`;
            item.dataset.userEmail = user.email;
            
            const checkbox = document.createElement('input');
            checkbox.type = 'checkbox';
            checkbox.id = `user-${user.id}`;
            checkbox.value = user.id;
            checkbox.dataset.userName = `${user.first_name} ${user.last_name}`;
            checkbox.addEventListener('change', updateMemberCounter);
            
            const label = document.createElement('label');
            label.htmlFor = `user-${user.id}`;
            label.textContent = `${user.first_name} ${user.last_name} (${user.email})`;
            
            item.appendChild(checkbox);
            item.appendChild(label);
            TeamsDOM.memberUserContainer.appendChild(item);
        });
        
        updateMemberCounter();
        setupMemberSearch();
    } catch (error) {
        console.error('Error loading users:', error);
        showError('Failed to load users');
    }
}

function setupMemberSearch() {
    if (!TeamsDOM.memberUserSearch) return;
    
    TeamsDOM.memberUserSearch.value = '';
    
    TeamsDOM.memberUserSearch.addEventListener('input', function() {
        const searchTerm = this.value.toLowerCase().trim();
        const items = TeamsDOM.memberUserContainer.querySelectorAll('.multiselect-item');
        
        let visibleCount = 0;
        items.forEach(item => {
            const userName = (item.dataset.userName || '').toLowerCase();
            const userEmail = (item.dataset.userEmail || '').toLowerCase();
            const matches = userName.includes(searchTerm) || userEmail.includes(searchTerm);
            
            if (matches) {
                item.style.display = 'flex';
                visibleCount++;
            } else {
                item.style.display = 'none';
            }
        });
        
        // Mostrar mensaje si no hay resultados
        const existingNoResults = TeamsDOM.memberUserContainer.querySelector('.no-search-results');
        if (existingNoResults) {
            existingNoResults.remove();
        }
        
        if (visibleCount === 0 && searchTerm) {
            const noResults = document.createElement('div');
            noResults.className = 'no-search-results';
            noResults.style.cssText = 'padding: 2rem; text-align: center; color: var(--text-muted);';
            noResults.textContent = 'No se encontraron usuarios';
            TeamsDOM.memberUserContainer.appendChild(noResults);
        }
    });
}

function updateMemberCounter() {
    if (!TeamsDOM.memberUserContainer || !TeamsDOM.memberUserCounter) return;
    
    const checkboxes = TeamsDOM.memberUserContainer.querySelectorAll('input[type="checkbox"]');
    const selectedCount = Array.from(checkboxes).filter(cb => cb.checked).length;
    const totalCount = checkboxes.length;
    
    TeamsDOM.memberUserCounter.textContent = `${selectedCount} of ${totalCount} selected`;
}

async function saveAddMember() {
    if (!TeamsDOM.memberUserContainer) return;
    
    const checkboxes = TeamsDOM.memberUserContainer.querySelectorAll('input[type="checkbox"]:checked');
    const selectedUsers = Array.from(checkboxes).map(cb => ({
        id: parseInt(cb.value),
        name: cb.dataset.userName
    }));
    
    if (selectedUsers.length === 0) {
        showError('Please select at least one user');
        return;
    }

    const teamId = TeamsState.currentTeamForMembers.id;

    try{
        TeamsDOM.saveAddMemberBtn.disabled = true;
        TeamsDOM.saveAddMemberBtn.textContent = `Adding ${selectedUsers.length} user${selectedUsers.length > 1 ? 's' : ''}...`;

        let successCount = 0;
        let failedUsers = [];

        // Agregar cada usuario uno por uno
        for (const user of selectedUsers) {
            try {
                const response = await apiFetch(`/api/teams/${teamId}/members`, {
                    method: 'POST',
                    body: JSON.stringify({
                        user_id: user.id
                    })
                });

                const data = await response.json();

                if (response.ok && data.success) {
                    successCount++;
                } else {
                    failedUsers.push(`${user.name}: ${data.error || 'Unknown error'}`);
                }
            } catch (error) {
                failedUsers.push(`${user.name}: ${error.message}`);
            }
        }

        closeAddMemberModal();
        
        // Mostrar resumen
        if (successCount > 0) {
            if (failedUsers.length === 0) {
                showSuccessMessage(`${successCount} member${successCount > 1 ? 's' : ''} added successfully`);
            } else {
                showSuccessMessage(`${successCount} member${successCount > 1 ? 's' : ''} added. ${failedUsers.length} failed: ${failedUsers.join(', ')}`);
            }
        } else {
            showError(`Failed to add members: ${failedUsers.join(', ')}`);
        }
        
        await loadTeamMembers(teamId);
    } catch (error) {
        console.error('Error adding members:', error);
        showError(error.message || 'Failed to add members');
    } finally {
        TeamsDOM.saveAddMemberBtn.disabled = false;
        TeamsDOM.saveAddMemberBtn.textContent = 'Add Selected';
    }
}

async function removeMember(userId) {
    const teamId = TeamsState.currentTeamForMembers.id;

    if (!confirm('Are you sure you want to remove this member from the team?')) {
        return;
    }

    try {
        const response = await apiFetch(`/api/teams/${teamId}/members/${userId}`, {
            method: 'DELETE'
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to remove member');
        }

        showSuccessMessage('Member removed successfully');
        await loadTeamMembers(teamId);
    } catch (error) {
        console.error('Error removing member:', error);
        showError(error.message || 'Failed to remove member');
    }
}

window.removeMember = removeMember;

function openStatusModal(teamId, newStatus) {
    if (!TeamsState.isAdmin) {
        showError('Only administrators can change team status');
        return;
    }
    
    const targetTeam = TeamsState.records.find(t => t.id === teamId);
    if (!targetTeam) {
        showError('Team not found');
        return;
    }

    TeamsState.pendingStatusChange = { teamId, newStatus };
    TeamsDOM.statusModalName.textContent = targetTeam.name;

    if (newStatus) {
        TeamsDOM.statusModalTitle.textContent = 'Activate Team';
        TeamsDOM.statusModalMessage.textContent = 'Do you want to activate this team?';
        TeamsDOM.confirmStatusModalBtn.textContent = 'Activate';
        TeamsDOM.confirmStatusModalBtn.classList.remove('btn-danger');
        TeamsDOM.confirmStatusModalBtn.classList.add('btn-primary');
    } else {
        TeamsDOM.statusModalTitle.textContent = 'Deactivate Team';
        TeamsDOM.statusModalMessage.textContent = 'Do you want to deactivate this team?';
        TeamsDOM.confirmStatusModalBtn.textContent = 'Deactivate';
        TeamsDOM.confirmStatusModalBtn.classList.remove('btn-primary');
        TeamsDOM.confirmStatusModalBtn.classList.add('btn-danger');
    }

    TeamsDOM.statusModal.classList.remove('hidden');
}

window.openStatusModal = openStatusModal;

function closeStatusModal() {
    TeamsDOM.statusModal.classList.add('hidden');
    TeamsState.pendingStatusChange = null;
}

async function confirmStatusChange() {
    if (!TeamsState.pendingStatusChange) {
        closeStatusModal();
        return;
    }

    const { teamId, newStatus } = TeamsState.pendingStatusChange;

    try {
        let response;
        if (newStatus) {
            response = await apiFetch(`/api/teams/${teamId}`, {
                method: 'PUT',
                body: JSON.stringify({
                    status: true
                })
            });
        } else {
            response = await apiFetch(`/api/teams/${teamId}`, {
                method: 'DELETE'
            });
        }

        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to update team status');
        }

        closeStatusModal();
        const successMessage = newStatus ? 'Team activated successfully' : 'Team deactivated successfully';
        showSuccessMessage(successMessage);
        loadTeams();
    } catch (error) {
        console.error('Status change error:', error);
        showError(error.message || 'Failed to update team status');
    }
}

function formatDate(dateString) {
    if (!dateString) return '--';
    const date = new Date(dateString);
    if (Number.isNaN(date.getTime())) return dateString;
    return date.toLocaleDateString();
}

function getRoleLabel(role) {
    switch (Number(role)) {
        case 0:
            return 'Administrator';
        case 1:
            return 'Supervisor';
        case 2:
        default:
            return 'Standard User';
    }
}

// Nota: escapeHtml ahora esta en utils.js
// Nota: showSuccessMessage se usa de utils.js (toast global)

