/* USERS MANAGEMENT SCRIPT */

const UsersState = {
    records: [],
    sessionUser: null,
    isEditing: false,
    editingUser: null,
    pendingStatusChange: null,
    pendingApproval: null,
    isLoading: false,
    showInactive: false,
    activeTab: 'active', // 'active' or 'pending'
    filterRole: '',
    filterTeam: '',
    availableTeams: [],
    // Pagination
    currentPage: 1,
    perPage: 10,
    totalUsers: 0,
    totalPages: 0,
    pendingCount: 0
};

const UsersDOM = {
    tableContainer: document.getElementById('usersTableContainer'),
    loadingPlaceholder: document.getElementById('loadingPlaceholder'),
    createUserBtn: document.getElementById('createUserBtn'),
    toggleInactiveBtn: document.getElementById('toggleInactiveBtn'),
    filterRole: document.getElementById('filterRole'),
    filterTeam: document.getElementById('filterTeam'),
    filtersRow: document.getElementById('filtersRow'),
    // Tabs
    activeUsersTab: document.getElementById('activeUsersTab'),
    pendingUsersTab: document.getElementById('pendingUsersTab'),
    pendingBadge: document.getElementById('pendingBadge'),
    // Pagination
    paginationContainer: document.getElementById('paginationContainer'),
    paginationInfo: document.getElementById('paginationInfo'),
    paginationPages: document.getElementById('paginationPages'),
    prevPageBtn: document.getElementById('prevPageBtn'),
    nextPageBtn: document.getElementById('nextPageBtn'),
    // User Modal
    userModal: document.getElementById('userModal'),
    userModalTitle: document.getElementById('userModalTitle'),
    closeUserModalBtn: document.getElementById('closeUserModalBtn'),
    cancelUserBtn: document.getElementById('cancelUserBtn'),
    saveUserBtn: document.getElementById('saveUserBtn'),
    userForm: document.getElementById('userForm'),
    userFirstName: document.getElementById('userFirstName'),
    userLastName: document.getElementById('userLastName'),
    userEmail: document.getElementById('userEmail'),
    userRole: document.getElementById('userRole'),
    userPassword: document.getElementById('userPassword'),
    userStatus: document.getElementById('userStatus'),
    // Status Modal
    statusModal: document.getElementById('userStatusModal'),
    closeStatusModalBtn: document.getElementById('closeUserStatusModalBtn'),
    cancelStatusModalBtn: document.getElementById('cancelUserStatusBtn'),
    confirmStatusModalBtn: document.getElementById('confirmUserStatusBtn'),
    statusModalTitle: document.getElementById('userStatusModalTitle'),
    statusModalMessage: document.getElementById('userStatusModalMessage'),
    statusModalName: document.getElementById('userStatusTargetName'),
    // Approval Modal
    approvalModal: document.getElementById('approvalModal'),
    closeApprovalModalBtn: document.getElementById('closeApprovalModalBtn'),
    cancelApprovalBtn: document.getElementById('cancelApprovalBtn'),
    rejectApprovalBtn: document.getElementById('rejectApprovalBtn'),
    confirmApprovalBtn: document.getElementById('confirmApprovalBtn'),
    approvalModalTitle: document.getElementById('approvalModalTitle'),
    approvalModalMessage: document.getElementById('approvalModalMessage'),
    approvalTargetName: document.getElementById('approvalTargetName'),
    approvalTargetEmail: document.getElementById('approvalTargetEmail'),
    approvalRole: document.getElementById('approvalRole'),
    approvalRoleGroup: document.getElementById('approvalRoleGroup'),
    // Error Modal
    errorModal: document.getElementById('errorModal'),
    errorMessage: document.getElementById('errorMessage'),
    closeErrorModalBtn: document.getElementById('closeErrorModalBtn'),
    closeErrorBtn: document.getElementById('closeErrorBtn')
};

document.addEventListener('DOMContentLoaded', () => {
    if (!UsersDOM.tableContainer) {
        return;
    }
    if (!initializeUsersPage()) {
        return;
    }
    
    // Iniciar renovacion automatica de token para evitar expiracion de sesion
    if (typeof SessionManager !== 'undefined' && SessionManager.startTokenRefresh) {
        SessionManager.startTokenRefresh();
    }
    
    attachUserEventListeners();
    updateToggleInactiveButton();
    loadTeamsForFilter();
    loadUsers();
});

window.addEventListener('languageChanged', () => {
    updateToggleInactiveButton();
});

function initializeUsersPage() {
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
        const storedUser = localStorage.getItem('user');
        if (!storedUser) {
            window.location.href = './login.html';
            return false;
        }
        user = JSON.parse(storedUser);
    }
    
    if (user.role !== 0) {
        showError('Only administrators can access the users directory.');
        setTimeout(() => {
            window.location.href = './index.html';
        }, 1500);
        return false;
    }
    UsersState.sessionUser = user;
    return true;
}

function attachUserEventListeners() {
    // Tabs
    if (UsersDOM.activeUsersTab) {
        UsersDOM.activeUsersTab.addEventListener('click', () => switchTab('active'));
    }
    if (UsersDOM.pendingUsersTab) {
        UsersDOM.pendingUsersTab.addEventListener('click', () => switchTab('pending'));
    }
    
    // Buttons
    if (UsersDOM.createUserBtn) {
        UsersDOM.createUserBtn.addEventListener('click', openCreateUserModal);
    }
    if (UsersDOM.toggleInactiveBtn) {
        UsersDOM.toggleInactiveBtn.addEventListener('click', toggleInactiveFilter);
    }
    
    // Filters
    if (UsersDOM.filterRole) {
        UsersDOM.filterRole.addEventListener('change', handleRoleFilterChange);
    }
    if (UsersDOM.filterTeam) {
        UsersDOM.filterTeam.addEventListener('change', handleTeamFilterChange);
    }
    
    // Pagination
    if (UsersDOM.prevPageBtn) {
        UsersDOM.prevPageBtn.addEventListener('click', () => changePage(-1));
    }
    if (UsersDOM.nextPageBtn) {
        UsersDOM.nextPageBtn.addEventListener('click', () => changePage(1));
    }
    
    // User Modal
    if (UsersDOM.closeUserModalBtn) {
        UsersDOM.closeUserModalBtn.addEventListener('click', closeUserModal);
    }
    if (UsersDOM.cancelUserBtn) {
        UsersDOM.cancelUserBtn.addEventListener('click', closeUserModal);
    }
    if (UsersDOM.saveUserBtn) {
        UsersDOM.saveUserBtn.addEventListener('click', saveUser);
    }
    
    // Status Modal
    if (UsersDOM.closeStatusModalBtn) {
        UsersDOM.closeStatusModalBtn.addEventListener('click', closeStatusModal);
    }
    if (UsersDOM.cancelStatusModalBtn) {
        UsersDOM.cancelStatusModalBtn.addEventListener('click', closeStatusModal);
    }
    if (UsersDOM.confirmStatusModalBtn) {
        UsersDOM.confirmStatusModalBtn.addEventListener('click', confirmStatusChange);
    }
    
    // Approval Modal
    if (UsersDOM.closeApprovalModalBtn) {
        UsersDOM.closeApprovalModalBtn.addEventListener('click', closeApprovalModal);
    }
    if (UsersDOM.cancelApprovalBtn) {
        UsersDOM.cancelApprovalBtn.addEventListener('click', closeApprovalModal);
    }
    if (UsersDOM.rejectApprovalBtn) {
        UsersDOM.rejectApprovalBtn.addEventListener('click', rejectPendingUser);
    }
    if (UsersDOM.confirmApprovalBtn) {
        UsersDOM.confirmApprovalBtn.addEventListener('click', approvePendingUser);
    }
    
    // Error Modal
    if (UsersDOM.closeErrorModalBtn) {
        UsersDOM.closeErrorModalBtn.addEventListener('click', () => UsersDOM.errorModal.classList.add('hidden'));
    }
    if (UsersDOM.closeErrorBtn) {
        UsersDOM.closeErrorBtn.addEventListener('click', () => UsersDOM.errorModal.classList.add('hidden'));
    }
}

function switchTab(tabName) {
    UsersState.activeTab = tabName;
    UsersState.currentPage = 1;
    
    // Update tab UI
    if (UsersDOM.activeUsersTab) {
        UsersDOM.activeUsersTab.classList.toggle('active', tabName === 'active');
    }
    if (UsersDOM.pendingUsersTab) {
        UsersDOM.pendingUsersTab.classList.toggle('active', tabName === 'pending');
    }
    
    // Show/hide filters and inactive button (only for active tab)
    if (UsersDOM.filtersRow) {
        UsersDOM.filtersRow.style.display = tabName === 'active' ? 'flex' : 'none';
    }
    if (UsersDOM.toggleInactiveBtn) {
        UsersDOM.toggleInactiveBtn.style.display = tabName === 'active' ? 'inline-flex' : 'none';
    }
    
    loadUsers();
}

async function loadUsers() {
    try {
        UsersState.isLoading = true;
        toggleUsersLoading(true);

        const params = new URLSearchParams();
        
        // Pagination
        params.append('page', UsersState.currentPage.toString());
        params.append('per_page', UsersState.perPage.toString());

        if (UsersState.activeTab === 'pending') {
            params.append('only_pending', 'true');
        } else {
            if (UsersState.showInactive) {
                params.append('only_inactive', 'true');
            } else {
                params.append('include_inactive', 'false');
            }
            
            // Filters (only for active tab)
            if (UsersState.filterRole !== '') {
                params.append('role', UsersState.filterRole);
            }
            if (UsersState.filterTeam !== '') {
                params.append('team_id', UsersState.filterTeam);
            }
        }

        const url = `/api/users?${params.toString()}`;
        const response = await apiFetch(url);
        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to load users');
        }

        UsersState.records = data.users || [];
        
        // Pagination data
        if (data.pagination) {
            UsersState.totalUsers = data.pagination.total;
            UsersState.totalPages = data.pagination.total_pages;
            UsersState.currentPage = data.pagination.page;
        }
        
        // Pending count for badge
        if (data.pending_count !== undefined) {
            UsersState.pendingCount = data.pending_count;
            updatePendingBadge();
        }
        
        // Sort users
        UsersState.records.sort((a, b) => {
            const roleA = Number(a.role);
            const roleB = Number(b.role);
            
            if (roleA !== roleB) {
                return roleA - roleB;
            }
            
            const nameA = `${a.first_name || ''} ${a.last_name || ''}`.trim().toLowerCase();
            const nameB = `${b.first_name || ''} ${b.last_name || ''}`.trim().toLowerCase();
            const sortKeyA = nameA || (a.email || '').toLowerCase();
            const sortKeyB = nameB || (b.email || '').toLowerCase();
            return sortKeyA.localeCompare(sortKeyB);
        });
        
        UsersState.isLoading = false;
        toggleUsersLoading(false);
        
        if (UsersState.activeTab === 'pending') {
            renderPendingUsersTable(UsersState.records);
        } else {
            renderUsersTable(UsersState.records);
        }
        
        updatePagination();
    } catch (error) {
        console.error('Error loading users:', error);
        UsersState.isLoading = false;
        toggleUsersLoading(false);
        showError(error.message || 'Unable to load users');
        renderUsersEmptyState();
    }
}

function updatePendingBadge() {
    if (UsersDOM.pendingBadge) {
        if (UsersState.pendingCount > 0) {
            UsersDOM.pendingBadge.textContent = UsersState.pendingCount;
            UsersDOM.pendingBadge.classList.remove('hidden');
        } else {
            UsersDOM.pendingBadge.classList.add('hidden');
        }
    }
}

function updatePagination() {
    if (!UsersDOM.paginationContainer) return;
    
    const start = UsersState.totalUsers === 0 ? 0 : (UsersState.currentPage - 1) * UsersState.perPage + 1;
    const end = Math.min(UsersState.currentPage * UsersState.perPage, UsersState.totalUsers);
    
    if (UsersDOM.paginationInfo) {
        UsersDOM.paginationInfo.textContent = `Showing ${start}-${end} of ${UsersState.totalUsers} users`;
    }
    
    if (UsersDOM.paginationPages) {
        UsersDOM.paginationPages.textContent = `Page ${UsersState.currentPage} of ${UsersState.totalPages || 1}`;
    }
    
    if (UsersDOM.prevPageBtn) {
        UsersDOM.prevPageBtn.disabled = UsersState.currentPage <= 1;
    }
    
    if (UsersDOM.nextPageBtn) {
        UsersDOM.nextPageBtn.disabled = UsersState.currentPage >= UsersState.totalPages;
    }
    
    // Hide pagination if only one page
    UsersDOM.paginationContainer.style.display = UsersState.totalPages <= 1 ? 'none' : 'flex';
}

function changePage(delta) {
    const newPage = UsersState.currentPage + delta;
    if (newPage >= 1 && newPage <= UsersState.totalPages) {
        UsersState.currentPage = newPage;
        loadUsers();
    }
}

function toggleUsersLoading(isLoading) {
    if (UsersDOM.loadingPlaceholder) {
        UsersDOM.loadingPlaceholder.style.display = isLoading ? 'block' : 'none';
    }
    if (UsersDOM.tableContainer) {
        if (isLoading) {
            UsersDOM.tableContainer.style.display = 'none';
        } else {
            UsersDOM.tableContainer.style.display = 'block';
        }
    }
}

function toggleInactiveFilter() {
    UsersState.showInactive = !UsersState.showInactive;
    UsersState.currentPage = 1;
    updateToggleInactiveButton();
    loadUsers();
}

function handleRoleFilterChange() {
    UsersState.filterRole = UsersDOM.filterRole.value;
    UsersState.currentPage = 1;
    loadUsers();
}

function handleTeamFilterChange() {
    UsersState.filterTeam = UsersDOM.filterTeam.value;
    UsersState.currentPage = 1;
    loadUsers();
}

async function loadTeamsForFilter() {
    try {
        const response = await apiFetch('/api/users/filters/teams');
        const data = await response.json();
        
        if (!response.ok || !data.success) {
            console.error('Failed to load teams for filter');
            return;
        }
        
        UsersState.availableTeams = data.teams || [];
        populateTeamFilter();
    } catch (error) {
        console.error('Error loading teams for filter:', error);
    }
}

function populateTeamFilter() {
    if (!UsersDOM.filterTeam) return;
    
    UsersDOM.filterTeam.innerHTML = '<option value="">All Teams</option>';
    
    UsersState.availableTeams.forEach(team => {
        const option = document.createElement('option');
        option.value = team.id;
        option.textContent = team.name;
        UsersDOM.filterTeam.appendChild(option);
    });
}

function updateToggleInactiveButton() {
    if (!UsersDOM.toggleInactiveBtn) return;
    const label = UsersState.showInactive ? 'Show Active' : 'Show Inactive';
    const span = UsersDOM.toggleInactiveBtn.querySelector('span');
    if (span) {
        span.textContent = label;
    } else {
        UsersDOM.toggleInactiveBtn.textContent = label;
    }
}

function renderUsersTable(users) {
    if (!UsersDOM.tableContainer) return;
    if (!users || users.length === 0) {
        renderUsersEmptyState();
        return;
    }

    const rows = users.map(user => {
        const fullName = `${escapeHtml(user.first_name || '')} ${escapeHtml(user.last_name || '')}`.trim();
        const createdAt = formatDate(user.created_at);
        const roleLabel = getRoleLabel(user.role);
        const teamsHtml = renderUserTeams(user.teams || []);

        return `
            <tr class="${user.state ? '' : 'inactive'}">
                <td>
                    <strong>${fullName || escapeHtml(user.email)}</strong>
                    <div style="font-size: 0.85rem; color: var(--text-muted, #7f8ea3);">
                        ${escapeHtml(user.email)}
                    </div>
                </td>
                <td>${roleLabel}</td>
                <td>${teamsHtml}</td>
                <td>${createdAt}</td>
                <td>
                    <div class="action-buttons">
                        <button class="btn-icon btn-icon-primary" onclick="editUser(${user.id})" title="Edit user">
                            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"></path>
                                <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"></path>
                            </svg>
                        </button>
                        ${renderStatusActionButton(user)}
                    </div>
                </td>
            </tr>
        `;
    }).join('');

    UsersDOM.tableContainer.innerHTML = `
        <table class="agents-table">
            <thead>
                <tr>
                    <th>User</th>
                    <th>Role</th>
                    <th>Teams</th>
                    <th>Created</th>
                    <th>Actions</th>
                </tr>
            </thead>
            <tbody>${rows}</tbody>
        </table>
    `;
}

function renderPendingUsersTable(users) {
    if (!UsersDOM.tableContainer) return;
    if (!users || users.length === 0) {
        renderPendingEmptyState();
        return;
    }

    const rows = users.map(user => {
        const fullName = `${escapeHtml(user.first_name || '')} ${escapeHtml(user.last_name || '')}`.trim();
        const createdAt = formatDate(user.created_at);

        return `
            <tr class="pending-row">
                <td>
                    <strong>${fullName || escapeHtml(user.email)}</strong>
                    <div style="font-size: 0.85rem; color: var(--text-muted, #7f8ea3);">
                        ${escapeHtml(user.email)}
                    </div>
                </td>
                <td>
                    <span class="pending-status-badge">
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <circle cx="12" cy="12" r="10"></circle>
                            <polyline points="12 6 12 12 16 14"></polyline>
                        </svg>
                        Pending
                    </span>
                </td>
                <td>${createdAt}</td>
                <td>
                    <div class="action-buttons">
                        <button class="btn btn-primary btn-sm" onclick="openApprovalModal(${user.id})" title="Review request">
                            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <path d="M9 11l3 3L22 4"></path>
                                <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"></path>
                            </svg>
                            Review
                        </button>
                    </div>
                </td>
            </tr>
        `;
    }).join('');

    UsersDOM.tableContainer.innerHTML = `
        <table class="agents-table">
            <thead>
                <tr>
                    <th>User</th>
                    <th>Status</th>
                    <th>Requested</th>
                    <th>Actions</th>
                </tr>
            </thead>
            <tbody>${rows}</tbody>
        </table>
    `;
}

function renderStatusActionButton(user) {
    if (user.state) {
        return `
            <button class="btn-icon btn-icon-danger" onclick="openStatusModal(${user.id}, false)" title="Deactivate user">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <polyline points="3 6 5 6 21 6"></polyline>
                    <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                </svg>
            </button>
        `;
    }
    return `
        <button class="btn-icon btn-icon-primary" onclick="openStatusModal(${user.id}, true)" title="Activate user">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <line x1="12" y1="5" x2="12" y2="19"></line>
                <line x1="5" y1="12" x2="19" y2="12"></line>
            </svg>
        </button>
    `;
}

function renderUsersEmptyState() {
    if (!UsersDOM.tableContainer) return;
    if (UsersState.isLoading) return;
    
    const title = UsersState.showInactive ? 'No Inactive Users' : 'No Users Found';
    const description = UsersState.showInactive 
        ? 'There are no inactive accounts at the moment.' 
        : 'Start by creating your first user to grant access to the platform.';
    
    UsersDOM.tableContainer.innerHTML = `
        <div class="empty-state">
            <svg width="80" height="80" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path>
                <circle cx="12" cy="7" r="4"></circle>
            </svg>
            <h3>${title}</h3>
            <p>${description}</p>
        </div>
    `;
    UsersDOM.tableContainer.style.display = 'block';
}

function renderPendingEmptyState() {
    if (!UsersDOM.tableContainer) return;
    if (UsersState.isLoading) return;
    
    UsersDOM.tableContainer.innerHTML = `
        <div class="empty-state">
            <svg width="80" height="80" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                <circle cx="12" cy="12" r="10"></circle>
                <polyline points="12 6 12 12 16 14"></polyline>
            </svg>
            <h3>No Pending Requests</h3>
            <p>There are no registration requests pending approval.</p>
        </div>
    `;
    UsersDOM.tableContainer.style.display = 'block';
}

// User Modal Functions
function openCreateUserModal() {
    UsersState.isEditing = false;
    UsersState.editingUser = null;
    UsersDOM.userForm.reset();
    UsersDOM.userPassword.required = true;
    UsersDOM.userStatus.value = 'true';

    UsersDOM.userModalTitle.textContent = 'Create User';
    UsersDOM.userModal.classList.remove('hidden');
}

function editUser(userId) {
    const user = UsersState.records.find(u => u.id === userId);
    if (!user) {
        showError('User not found');
        return;
    }

    UsersState.isEditing = true;
    UsersState.editingUser = user;
    UsersDOM.userFirstName.value = user.first_name || '';
    UsersDOM.userLastName.value = user.last_name || '';
    UsersDOM.userEmail.value = user.email || '';
    UsersDOM.userRole.value = Number(user.role);
    UsersDOM.userStatus.value = user.state ? 'true' : 'false';
    UsersDOM.userPassword.value = '';
    UsersDOM.userPassword.required = false;

    UsersDOM.userModalTitle.textContent = 'Edit User';
    UsersDOM.userModal.classList.remove('hidden');
}

window.editUser = editUser;

function closeUserModal() {
    UsersDOM.userModal.classList.add('hidden');
    UsersDOM.userForm.reset();
    UsersState.isEditing = false;
    UsersState.editingUser = null;
    UsersDOM.userPassword.required = true;
}

async function saveUser() {
    if (!UsersDOM.userForm.checkValidity()) {
        UsersDOM.userForm.reportValidity();
        return;
    }

    const payload = {
        first_name: UsersDOM.userFirstName.value.trim(),
        last_name: UsersDOM.userLastName.value.trim(),
        email: UsersDOM.userEmail.value.trim(),
        role: Number(UsersDOM.userRole.value),
        state: UsersDOM.userStatus.value === 'true'
    };

    const passwordValue = UsersDOM.userPassword.value.trim();
    if (!UsersState.isEditing || passwordValue) {
        payload.password = passwordValue;
    }

    if (!payload.password && !UsersState.isEditing) {
        showError('Password is required');
        return;
    }

    UsersDOM.saveUserBtn.disabled = true;
    UsersDOM.saveUserBtn.textContent = UsersState.isEditing ? 'Saving...' : 'Creating...';

    try {
        const url = UsersState.isEditing ? `/api/users/${UsersState.editingUser.id}` : '/api/users';
        const method = UsersState.isEditing ? 'PUT' : 'POST';

        const response = await apiFetch(url, {
            method,
            body: JSON.stringify(payload)
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to save user');
        }

        closeUserModal();
        const successMessage = UsersState.isEditing ? 'User updated successfully' : 'User created successfully';
        showSuccessMessage(successMessage);
        loadUsers();
    } catch (error) {
        console.error('Error saving user:', error);
        showError(error.message || 'Failed to save user');
    } finally {
        UsersDOM.saveUserBtn.disabled = false;
        UsersDOM.saveUserBtn.textContent = 'Save User';
    }
}

// Status Modal Functions
function openStatusModal(userId, newState) {
    const targetUser = UsersState.records.find(u => u.id === userId);
    if (!targetUser) {
        showError('User not found');
        return;
    }

    UsersState.pendingStatusChange = { userId, newState };
    UsersDOM.statusModalName.textContent = `${targetUser.first_name || ''} ${targetUser.last_name || ''}`.trim() || targetUser.email;

    if (newState) {
        UsersDOM.statusModalTitle.textContent = 'Activate User';
        UsersDOM.statusModalMessage.textContent = 'Do you want to activate this account?';
        UsersDOM.confirmStatusModalBtn.textContent = 'Activate';
        UsersDOM.confirmStatusModalBtn.classList.remove('btn-danger');
        UsersDOM.confirmStatusModalBtn.classList.add('btn-primary');
    } else {
        UsersDOM.statusModalTitle.textContent = 'Deactivate User';
        UsersDOM.statusModalMessage.textContent = 'Do you want to deactivate this account?';
        UsersDOM.confirmStatusModalBtn.textContent = 'Deactivate';
        UsersDOM.confirmStatusModalBtn.classList.remove('btn-primary');
        UsersDOM.confirmStatusModalBtn.classList.add('btn-danger');
    }

    UsersDOM.statusModal.classList.remove('hidden');
}

window.openStatusModal = openStatusModal;

function closeStatusModal() {
    UsersDOM.statusModal.classList.add('hidden');
    UsersState.pendingStatusChange = null;
}

async function confirmStatusChange() {
    if (!UsersState.pendingStatusChange) {
        closeStatusModal();
        return;
    }

    const { userId, newState } = UsersState.pendingStatusChange;

    try {
        let response;
        if (newState) {
            response = await apiFetch(`/api/users/${userId}`, {
                method: 'PUT',
                body: JSON.stringify({
                    state: true
                })
            });
        } else {
            response = await apiFetch(`/api/users/${userId}`, {
                method: 'DELETE'
            });
        }

        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to update user status');
        }

        closeStatusModal();
        const successMessage = newState ? 'User activated successfully' : 'User deactivated successfully';
        showSuccessMessage(successMessage);
        loadUsers();
    } catch (error) {
        console.error('Status change error:', error);
        showError(error.message || 'Failed to update user status');
    }
}

// Approval Modal Functions
function openApprovalModal(userId) {
    const targetUser = UsersState.records.find(u => u.id === userId);
    if (!targetUser) {
        showError('User not found');
        return;
    }

    UsersState.pendingApproval = targetUser;
    UsersDOM.approvalTargetName.textContent = `${targetUser.first_name || ''} ${targetUser.last_name || ''}`.trim();
    UsersDOM.approvalTargetEmail.textContent = targetUser.email;
    UsersDOM.approvalRole.value = '2'; // Default to Standard User

    UsersDOM.approvalModal.classList.remove('hidden');
}

window.openApprovalModal = openApprovalModal;

function closeApprovalModal() {
    UsersDOM.approvalModal.classList.add('hidden');
    UsersState.pendingApproval = null;
}

async function approvePendingUser() {
    if (!UsersState.pendingApproval) {
        closeApprovalModal();
        return;
    }

    const userId = UsersState.pendingApproval.id;
    const newRole = Number(UsersDOM.approvalRole.value);

    UsersDOM.confirmApprovalBtn.disabled = true;
    UsersDOM.confirmApprovalBtn.textContent = 'Approving...';

    try {
        const response = await apiFetch(`/api/users/${userId}`, {
            method: 'PUT',
            body: JSON.stringify({
                role: newRole,
                state: true
            })
        });

        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to approve user');
        }

        closeApprovalModal();
        showSuccessMessage('User approved successfully');
        loadUsers();
    } catch (error) {
        console.error('Approval error:', error);
        showError(error.message || 'Failed to approve user');
    } finally {
        UsersDOM.confirmApprovalBtn.disabled = false;
        UsersDOM.confirmApprovalBtn.textContent = 'Approve';
    }
}

async function rejectPendingUser() {
    if (!UsersState.pendingApproval) {
        closeApprovalModal();
        return;
    }

    const userId = UsersState.pendingApproval.id;

    UsersDOM.rejectApprovalBtn.disabled = true;
    UsersDOM.rejectApprovalBtn.textContent = 'Rejecting...';

    try {
        // Soft delete (deactivate) the user
        const response = await apiFetch(`/api/users/${userId}`, {
            method: 'DELETE'
        });

        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.error || 'Failed to reject user');
        }

        closeApprovalModal();
        showSuccessMessage('Registration request rejected');
        loadUsers();
    } catch (error) {
        console.error('Rejection error:', error);
        showError(error.message || 'Failed to reject user');
    } finally {
        UsersDOM.rejectApprovalBtn.disabled = false;
        UsersDOM.rejectApprovalBtn.textContent = 'Reject';
    }
}

// Utility Functions
function formatDate(dateString) {
    if (!dateString) return '--';
    const date = new Date(dateString);
    if (Number.isNaN(date.getTime())) return dateString;
    return date.toLocaleDateString();
}

function getRoleLabel(role) {
    switch (Number(role)) {
        case 0:
            return '<span class="role-badge badge-admin">ADMIN</span>';
        case 1:
            return '<span class="role-badge badge-supervisor">SUPERVISOR</span>';
        case 2:
        default:
            return '<span class="role-badge badge-user">USER</span>';
    }
}

function renderUserTeams(teams) {
    if (!teams || teams.length === 0) {
        return '<span style="color: var(--text-muted, #7f8ea3);">--</span>';
    }
    return teams.map(team => escapeHtml(team.name)).join(', ');
}
