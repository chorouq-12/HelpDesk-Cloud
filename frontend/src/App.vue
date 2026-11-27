
<script setup>
import { ref, computed, onMounted } from 'vue'
import axios from 'axios'
import {
  LayoutDashboard, Ticket, PlusCircle, Search,
  Bell, Clock, CheckCircle2, AlertCircle,
  RefreshCw, Headphones, Eye, Trash2, X, LogOut, Paperclip, Download
} from 'lucide-vue-next'

// URL relative : nginx (compose) ou l'Ingress (Kubernetes) route /api vers le back.
const API_URL = import.meta.env.VITE_API_URL || '/api'

const api = axios.create({ baseURL: API_URL })

const token = ref(sessionStorage.getItem('token') || '')
const currentUser = ref(null)
const authMode = ref('login')
const authForm = ref({ name: '', email: '', password: '' })
const authError = ref('')

const tickets = ref([])
const loading = ref(false)
const error = ref('')
const search = ref('')
const showForm = ref(false)
const selectedTicket = ref(null)
const showDetails = ref(false)
const attachments = ref([])
const uploading = ref(false)

const form = ref({
  title: '',
  description: '',
  priority: 'medium',
  category: 'technical'
})

api.interceptors.request.use((config) => {
  if (token.value) config.headers.Authorization = `Bearer ${token.value}`
  return config
})

api.interceptors.response.use(
  (response) => response,
  (err) => {
    if (err.response?.status === 401 && token.value) logout()
    return Promise.reject(err)
  }
)

const stats = computed(() => ({
  total: tickets.value.length,
  open: tickets.value.filter(t => t.status === 'open').length,
  progress: tickets.value.filter(t => t.status === 'in_progress').length,
  resolved: tickets.value.filter(t => t.status === 'resolved').length
}))

const filteredTickets = computed(() => {
  return tickets.value.filter(ticket =>
    ticket.title.toLowerCase().includes(search.value.toLowerCase())
  )
})

const initials = computed(() =>
  (currentUser.value?.name || 'U').trim().charAt(0).toUpperCase()
)

async function submitAuth() {
  authError.value = ''
  try {
    if (authMode.value === 'register') {
      await api.post('/register', authForm.value)
    }
    const { data } = await api.post('/login', {
      email: authForm.value.email,
      password: authForm.value.password
    })
    token.value = data.access_token
    sessionStorage.setItem('token', data.access_token)
    authForm.value = { name: '', email: '', password: '' }
    await loadSession()
  } catch (err) {
    const detail = err.response?.data?.detail
    authError.value = typeof detail === 'string'
      ? detail
      : 'Échec de l\'authentification. Vérifiez vos informations.'
  }
}

function logout() {
  token.value = ''
  currentUser.value = null
  tickets.value = []
  sessionStorage.removeItem('token')
}

async function loadSession() {
  const { data } = await api.get('/me')
  currentUser.value = data
  await loadTickets()
}

async function loadTickets() {
  loading.value = true
  error.value = ''

  try {
    const response = await api.get('/tickets')
    tickets.value = response.data
  } catch (err) {
    error.value = 'Impossible de récupérer les tickets. Vérifiez que le serveur API fonctionne.'
  } finally {
    loading.value = false
  }
}

async function createTicket() {
  if (!form.value.title.trim() || !form.value.description.trim()) {
    error.value = 'Veuillez remplir tous les champs obligatoires.'
    return
  }

  try {
    await api.post('/tickets', form.value)

    form.value = {
      title: '',
      description: '',
      priority: 'medium',
      category: 'technical'
    }

    showForm.value = false
    error.value = ''
    await loadTickets()
  } catch (err) {
    error.value = 'Erreur lors de la création du ticket.'
  }
}

async function updateStatus(ticket) {
  const newStatus = ticket.status === 'open' ? 'in_progress' : 'resolved'

  try {
    await api.patch(`/tickets/${ticket.id}/status`, { status: newStatus })
    await loadTickets()
  } catch (err) {
    error.value = 'Impossible de modifier le statut.'
  }
}

function statusLabel(status) {
  const labels = {
    open: 'Ouvert',
    in_progress: 'En cours',
    resolved: 'Résolu'
  }
  return labels[status] || status
}

function priorityLabel(priority) {
  const labels = {
    low: 'Faible',
    medium: 'Moyenne',
    high: 'Haute'
  }
  return labels[priority] || priority
}

function attachmentLabel(status) {
  const labels = {
    pending: 'Analyse en cours',
    clean: 'Vérifié',
    rejected: 'Rejeté'
  }
  return labels[status] || status
}

async function loadAttachments(ticketId) {
  try {
    const { data } = await api.get(`/tickets/${ticketId}/attachments`)
    attachments.value = data
  } catch (err) {
    attachments.value = []
  }
}

async function openTicket(ticketId) {
  try {
    const response = await api.get(`/tickets/${ticketId}`)
    selectedTicket.value = response.data
    showDetails.value = true
    await loadAttachments(ticketId)
  } catch (err) {
    error.value = 'Impossible de charger les détails du ticket.'
  }
}

async function uploadAttachment(event) {
  const file = event.target.files[0]
  if (!file || !selectedTicket.value) return

  const body = new FormData()
  body.append('file', file)
  uploading.value = true
  try {
    await api.post(`/tickets/${selectedTicket.value.id}/attachments`, body)
    await loadAttachments(selectedTicket.value.id)
  } catch (err) {
    error.value = err.response?.data?.detail || 'Échec de l\'envoi du fichier.'
  } finally {
    uploading.value = false
    event.target.value = ''
  }
}

async function downloadAttachment(attachment) {
  try {
    const { data } = await api.get(
      `/tickets/${attachment.ticket_id}/attachments/${attachment.id}/download`,
      { responseType: 'blob' }
    )
    const url = URL.createObjectURL(data)
    const link = document.createElement('a')
    link.href = url
    link.download = attachment.filename
    link.click()
    URL.revokeObjectURL(url)
  } catch (err) {
    error.value = 'Téléchargement impossible pour ce fichier.'
  }
}

async function deleteTicket(ticketId) {
  const confirmed = window.confirm(
    'Voulez-vous vraiment supprimer ce ticket ?'
  )

  if (!confirmed) return

  try {
    await api.delete(`/tickets/${ticketId}`)
    await loadTickets()
    showDetails.value = false
    selectedTicket.value = null
  } catch (err) {
    error.value = 'Erreur lors de la suppression du ticket.'
  }
}

onMounted(async () => {
  if (token.value) {
    try {
      await loadSession()
    } catch (err) {
      logout()
    }
  }
})
</script>

<template>
  <div v-if="!token" class="login-page">
    <form class="login-card" @submit.prevent="submitAuth">
      <div class="brand-icon login-icon"><Headphones :size="25" /></div>
      <h2>HelpDesk Cloud</h2>
      <p class="login-sub">
        {{ authMode === 'login' ? 'Connectez-vous pour accéder à vos tickets.' : 'Créez votre compte.' }}
      </p>

      <div v-if="authError" class="error-message">
        <AlertCircle :size="18" /> {{ authError }}
      </div>

      <template v-if="authMode === 'register'">
        <label>Nom</label>
        <input v-model="authForm.name" required autocomplete="name" />
      </template>

      <label>Email</label>
      <input v-model="authForm.email" type="email" required autocomplete="email" />

      <label>Mot de passe (8 caractères minimum)</label>
      <input
        v-model="authForm.password" type="password" required minlength="8"
        :autocomplete="authMode === 'login' ? 'current-password' : 'new-password'"
      />

      <button type="submit" class="primary-button submit-button">
        {{ authMode === 'login' ? 'Se connecter' : 'Créer le compte' }}
      </button>

      <a class="login-switch" @click="authMode = authMode === 'login' ? 'register' : 'login'; authError = ''">
        {{ authMode === 'login' ? 'Pas de compte ? S\'inscrire' : 'Déjà inscrit ? Se connecter' }}
      </a>
    </form>
  </div>

  <div v-else class="app-layout">

    <aside class="sidebar">
      <div class="brand">
        <div class="brand-icon">
          <Headphones :size="25" />
        </div>
        <div>
          <h2>HelpDesk</h2>
          <span>CLOUD PLATFORM</span>
        </div>
      </div>

      <p class="menu-label">MENU PRINCIPAL</p>

      <nav>
        <a class="nav-item active">
          <LayoutDashboard :size="19" />
          Dashboard
        </a>

        <a class="nav-item">
          <Ticket :size="19" />
          Tous les tickets
        </a>

        <a class="nav-item" @click="showForm = true">
          <PlusCircle :size="19" />
          Nouveau ticket
        </a>
      </nav>

      <div class="sidebar-bottom">
        <div class="support-box">
          <Headphones :size="24" />
          <strong>Besoin d'aide ?</strong>
          <p>Notre équipe est là pour vous accompagner.</p>
        </div>
        <div class="profile">
          <div class="avatar">{{ initials }}</div>
          <div>
            <strong>{{ currentUser?.name || 'Utilisateur' }}</strong>
            <span>{{ currentUser?.role === 'admin' ? 'Administrateur' : 'Compte standard' }}</span>
          </div>
          <button class="icon-button" title="Se déconnecter" @click="logout">
            <LogOut :size="18" />
          </button>
        </div>
      </div>
    </aside>

    <main class="main-content">

      <header class="topbar">
        <div>
          <span class="breadcrumb">Workspace / Overview</span>
          <h1>Dashboard</h1>
        </div>

        <div class="top-actions">
          <button class="icon-button">
            <Bell :size="20" />
          </button>
          <div class="user-avatar">{{ initials }}</div>
        </div>
      </header>

      <section class="welcome">
        <div>
          <span class="welcome-tag">ESPACE SUPPORT</span>
          <h2>Bienvenue sur HelpDesk Cloud 👋</h2>
          <p>Suivez et gérez toutes vos demandes d'assistance.</p>
        </div>

        <button class="primary-button" @click="showForm = true">
          <PlusCircle :size="18" />
          Créer un ticket
        </button>
      </section>

      <div v-if="error" class="error-message">
        <AlertCircle :size="18" />
        {{ error }}
      </div>

      <section class="stats-grid">
        <div class="stat-card">
          <div class="stat-icon blue"><Ticket /></div>
          <span>Total des tickets</span>
          <h2>{{ stats.total }}</h2>
        </div>

        <div class="stat-card">
          <div class="stat-icon orange"><Clock /></div>
          <span>Tickets ouverts</span>
          <h2>{{ stats.open }}</h2>
        </div>

        <div class="stat-card">
          <div class="stat-icon purple"><RefreshCw /></div>
          <span>En cours</span>
          <h2>{{ stats.progress }}</h2>
        </div>

        <div class="stat-card">
          <div class="stat-icon green"><CheckCircle2 /></div>
          <span>Tickets résolus</span>
          <h2>{{ stats.resolved }}</h2>
        </div>
      </section>

      <section class="tickets-section">
        <div class="section-header">
          <div>
            <h2>Demandes récentes</h2>
            <p>Consultez et gérez vos demandes d'assistance.</p>
          </div>

          <button class="refresh-button" @click="loadTickets">
            <RefreshCw :size="16" />
            Actualiser
          </button>
        </div>

        <div class="table-toolbar">
          <div class="search-box">
            <Search :size="18" />
            <input v-model="search" placeholder="Rechercher un ticket..." />
          </div>
        </div>

        <div v-if="loading" class="empty-state">
          Chargement des tickets...
        </div>

        <div v-else-if="filteredTickets.length === 0" class="empty-state">
          <Ticket :size="36" />
          <h3>Aucun ticket trouvé</h3>
          <p>Créez votre première demande d'assistance.</p>
          <button class="primary-button" @click="showForm = true">
            Nouveau ticket
          </button>
        </div>

        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>SUJET</th>
                <th>CATÉGORIE</th>
                <th>PRIORITÉ</th>
                <th>STATUT</th>
                <th>ACTION</th>
              </tr>
            </thead>

            <tbody>
              <tr v-for="ticket in filteredTickets" :key="ticket.id">
                <td>
                  <strong>{{ ticket.title }}</strong>
                  <span class="ticket-id">#{{ ticket.id }}</span>
                </td>
                <td>{{ ticket.category }}</td>
                <td>
                  <span :class="['priority', ticket.priority]">
                    {{ priorityLabel(ticket.priority) }}
                  </span>
                </td>
                <td>
                  <span :class="['status', ticket.status]">
                    {{ statusLabel(ticket.status) }}
                  </span>
                </td>
                <td>
                  <div class="ticket-actions">
                    <button
                      class="action-button"
                      title="Voir les détails"
                      @click="openTicket(ticket.id)"
                    >
                      <Eye :size="15" />
                    </button>

                    <button
                      class="action-button"
                      title="Modifier le statut"
                      @click="updateStatus(ticket)"
                      :disabled="ticket.status === 'resolved'"
                    >
                      <RefreshCw :size="15" />
                    </button>

                    <button
                      class="delete-button"
                      title="Supprimer"
                      @click="deleteTicket(ticket.id)"
                    >
                      <Trash2 :size="15" />
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

    </main>

    <div v-if="showForm" class="modal-overlay" @click.self="showForm = false">
      <div class="modal">
        <div class="modal-header">
          <div>
            <h2>Créer un ticket</h2>
            <p>Décrivez votre problème pour obtenir de l'aide.</p>
          </div>
          <button class="close-button" @click="showForm = false">×</button>
        </div>

        <form @submit.prevent="createTicket">
          <label>Titre du ticket *</label>
          <input v-model="form.title" required placeholder="Ex : Problème de connexion" />

          <label>Description *</label>
          <textarea v-model="form.description" required rows="4"
            placeholder="Décrivez votre demande..."></textarea>

          <label>Catégorie</label>
          <select v-model="form.category">
            <option value="technical">Technique</option>
            <option value="account">Compte utilisateur</option>
            <option value="general">Général</option>
          </select>

          <label>Priorité</label>
          <select v-model="form.priority">
            <option value="low">Faible</option>
            <option value="medium">Moyenne</option>
            <option value="high">Haute</option>
          </select>

          <button type="submit" class="primary-button submit-button">
            Envoyer la demande
          </button>
        </form>
      </div>
    </div>


    <div
      v-if="showDetails && selectedTicket"
      class="modal-overlay"
      @click.self="showDetails = false"
    >
      <div class="modal">
        <div class="modal-header">
          <div>
            <span class="ticket-id">TICKET #{{ selectedTicket.id }}</span>
            <h2>{{ selectedTicket.title }}</h2>
          </div>
          <button class="close-button" @click="showDetails = false">
            <X :size="22" />
          </button>
        </div>

        <div class="ticket-details">
          <p><strong>Description</strong></p>
          <p>{{ selectedTicket.description }}</p>
          <p><strong>Catégorie :</strong> {{ selectedTicket.category }}</p>
          <p><strong>Priorité :</strong> {{ priorityLabel(selectedTicket.priority) }}</p>
          <p><strong>Statut :</strong> {{ statusLabel(selectedTicket.status) }}</p>
          <p>
            <strong>Date de création :</strong>
            {{ new Date(selectedTicket.created_at).toLocaleString('fr-FR') }}
          </p>
          <p><strong>Pièces jointes</strong></p>
          <ul class="attachment-list">
            <li v-for="a in attachments" :key="a.id">
              <Paperclip :size="14" />
              <span class="attachment-name">{{ a.filename }}</span>
              <span :class="['attachment-status', a.status]">{{ attachmentLabel(a.status) }}</span>
              <button
                class="action-button" title="Télécharger"
                :disabled="a.status === 'rejected'"
                @click="downloadAttachment(a)"
              >
                <Download :size="14" />
              </button>
            </li>
            <li v-if="attachments.length === 0" class="attachment-empty">Aucune pièce jointe.</li>
          </ul>
          <label class="upload-label">
            {{ uploading ? 'Envoi en cours…' : 'Ajouter un fichier (10 Mo max)' }}
            <input type="file" :disabled="uploading" @change="uploadAttachment" />
          </label>
          <button
            class="delete-button delete-full"
            @click="deleteTicket(selectedTicket.id)"
          >
            <Trash2 :size="16" />
            Supprimer ce ticket
          </button>
        </div>
      </div>
    </div>

  </div>
</template>
