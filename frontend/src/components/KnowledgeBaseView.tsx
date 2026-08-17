import { useState, useEffect, useRef } from 'react'
import {
  getCompanies,
  listKBDocuments,
  uploadKBDocument,
  deleteKBDocument,
} from '../api'

interface KnowledgeBaseViewProps {
  activeCompany: string
  onCompanyChange: (company: string) => void
  onPersonaExtracted?: (extracted: {
    value_proposition?: string
    primary_outcome?: string
    pain_points?: string
  }) => void
  onNavigateToQuickCall?: () => void
  onNavigateToCampaigns?: () => void
}

interface KBDocItem {
  filename: string
  size_bytes: number
  last_modified: string
}

export default function KnowledgeBaseView({
  activeCompany,
  onCompanyChange,
  onPersonaExtracted,
  onNavigateToQuickCall,
  onNavigateToCampaigns,
}: KnowledgeBaseViewProps) {
  const [companies, setCompanies] = useState<string[]>([])
  const [selectedCompany, setSelectedCompany] = useState<string>(activeCompany || 'Nimesa')
  const [isAddingCompany, setIsAddingCompany] = useState(false)
  const [newCompanyName, setNewCompanyName] = useState('')
  
  const [documents, setDocuments] = useState<KBDocItem[]>([])
  const [loadingDocs, setLoadingDocs] = useState(false)
  const [deletingFile, setDeletingFile] = useState<string | null>(null)
  
  // Ingestion Modal state
  const [uploading, setUploading] = useState(false)
  const [showIngestionModal, setShowIngestionModal] = useState(false)
  const [ingestionStep, setIngestionStep] = useState<number>(0)
  const [ingestionLog, setIngestionLog] = useState<string>('')
  const [notification, setNotification] = useState<{ type: 'success' | 'error'; message: string } | null>(null)

  const fileInputRef = useRef<HTMLInputElement>(null)

  // Load companies
  useEffect(() => {
    async function fetchCompanies() {
      try {
        const comps = await getCompanies()
        const names = comps.map(c => c.display_name || c.slug)
        if (names.length > 0) {
          setCompanies(names)
          if (!activeCompany && names[0]) {
            setSelectedCompany(names[0])
            onCompanyChange(names[0])
          }
        }
      } catch (err) {
        console.error('Failed to load companies:', err)
      }
    }
    fetchCompanies()
  }, [])

  // Sync selected company
  useEffect(() => {
    if (activeCompany) {
      setSelectedCompany(activeCompany)
    }
  }, [activeCompany])

  // Load documents when company changes
  const fetchDocs = async (company: string) => {
    if (!company) return
    setLoadingDocs(true)
    try {
      const res = await listKBDocuments(company)
      setDocuments(res.documents || [])
    } catch (err) {
      console.error('Failed to load documents:', err)
    } finally {
      setLoadingDocs(false)
    }
  }

  useEffect(() => {
    fetchDocs(selectedCompany)
  }, [selectedCompany])

  const handleCompanySelect = (comp: string) => {
    if (comp === '__add_new__') {
      setIsAddingCompany(true)
      return
    }
    setSelectedCompany(comp)
    onCompanyChange(comp)
  }

  const handleCreateCompany = () => {
    const trimmed = newCompanyName.trim()
    if (!trimmed) return
    if (!companies.includes(trimmed)) {
      setCompanies(prev => [...prev, trimmed])
    }
    setSelectedCompany(trimmed)
    onCompanyChange(trimmed)
    setIsAddingCompany(false)
    setNewCompanyName('')
  }

  // Document Upload & Ingestion
  const handleFileSelected = async (file: File) => {
    if (!file) return

    // 10MB limit
    if (file.size > 10 * 1024 * 1024) {
      setNotification({
        type: 'error',
        message: `File size (${(file.size / (1024 * 1024)).toFixed(1)} MB) exceeds maximum allowed limit of 10 MB.`,
      })
      return
    }

    setShowIngestionModal(true)
    setUploading(true)
    setIngestionStep(1)
    setIngestionLog(`Uploading "${file.name}" for ${selectedCompany}...`)

    try {
      setTimeout(() => {
        setIngestionStep(2)
        setIngestionLog(`Parsing text & chunking document content...`)
      }, 900)

      setTimeout(() => {
        setIngestionStep(3)
        setIngestionLog(`Generating Titan embeddings & updating FAISS S3 index...`)
      }, 2200)

      setTimeout(() => {
        setIngestionStep(4)
        setIngestionLog(`Syncing AWS Bedrock Knowledge Base & extracting persona...`)
      }, 4000)

      const res = await uploadKBDocument(selectedCompany, file)

      setIngestionStep(5)
      setIngestionLog(`Successfully ingested "${file.name}"!`)

      if (res.extracted_persona && onPersonaExtracted) {
        onPersonaExtracted(res.extracted_persona)
      }

      setNotification({
        type: 'success',
        message: `"${file.name}" was successfully indexed into knowledge base!`,
      })

      fetchDocs(selectedCompany)
    } catch (err: any) {
      setIngestionStep(-1)
      setIngestionLog(`Error ingesting document: ${err.message || err}`)
      setNotification({
        type: 'error',
        message: `Ingestion failed: ${err.message || err}`,
      })
    } finally {
      setUploading(false)
      if (fileInputRef.current) {
        fileInputRef.current.value = ''
      }
    }
  }

  // Delete Document
  const handleDeleteDoc = async (filename: string) => {
    if (!confirm(`Are you sure you want to remove "${filename}" from ${selectedCompany}'s knowledge base?`)) {
      return
    }
    setDeletingFile(filename)
    try {
      const res = await deleteKBDocument(selectedCompany, filename)
      setNotification({
        type: 'success',
        message: `"${filename}" removed. Knowledge base updated.`,
      })
      if (res.extracted_persona && onPersonaExtracted) {
        onPersonaExtracted(res.extracted_persona)
      }
      fetchDocs(selectedCompany)
    } catch (err: any) {
      setNotification({
        type: 'error',
        message: `Failed to delete document: ${err.message || err}`,
      })
    } finally {
      setDeletingFile(null)
    }
  }

  const formatFileSize = (bytes: number) => {
    if (!bytes || bytes <= 0) return '—'
    if (bytes < 1024) return `${bytes} B`
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  }

  const formatDate = (iso: string) => {
    if (!iso) return '—'
    try {
      const d = new Date(iso)
      return d.toLocaleDateString(undefined, {
        month: 'short',
        day: 'numeric',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
    } catch {
      return iso
    }
  }

  return (
    <div className="kb-view-container">
      {/* ── Top Header Bar ────────────────────────────────────────── */}
      <div className="kb-view-header">
        <div>
          <div className="kb-badge">KNOWLEDGE BASE & RAG</div>
          <h1 className="kb-title">Company Documents & Retrieval Context</h1>
          <p className="kb-subtitle">
            Upload product manuals, FAQs, sales decks, or whitepapers. Documents are vectorized into AWS Bedrock & FAISS for live voice call retrieval.
          </p>
        </div>

        <div className="kb-header-actions">
          {onNavigateToQuickCall && (
            <button className="btn-outline btn-sm" onClick={onNavigateToQuickCall}>
              📞 Quick Call
            </button>
          )}
          {onNavigateToCampaigns && (
            <button className="btn-outline btn-sm" onClick={onNavigateToCampaigns}>
              🚀 Campaigns
            </button>
          )}
        </div>
      </div>

      {/* ── Notification Banner ──────────────────────────────────── */}
      {notification && (
        <div className={`kb-notification-banner ${notification.type}`}>
          <span>{notification.message}</span>
          <button onClick={() => setNotification(null)}>✕</button>
        </div>
      )}

      {/* ── Company Selector Bar ─────────────────────────────────── */}
      <div className="kb-company-bar">
        <label className="kb-company-label">Active Company / Tenant:</label>
        {isAddingCompany ? (
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
            <input
              type="text"
              className="input kb-company-input"
              value={newCompanyName}
              onChange={e => setNewCompanyName(e.target.value)}
              placeholder="e.g. Acme Corp"
              autoFocus
              onKeyDown={e => {
                if (e.key === 'Enter') handleCreateCompany()
                if (e.key === 'Escape') setIsAddingCompany(false)
              }}
            />
            <button className="btn-primary btn-sm" onClick={handleCreateCompany}>Save</button>
            <button className="btn-outline btn-sm" onClick={() => setIsAddingCompany(false)}>Cancel</button>
          </div>
        ) : (
          <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
            <select
              className="select kb-company-select"
              value={selectedCompany}
              onChange={e => handleCompanySelect(e.target.value)}
            >
              {companies.map(c => (
                <option key={c} value={c}>{c}</option>
              ))}
              <option value="__add_new__">+ Add New Company...</option>
            </select>
            <span className="kb-doc-counter">
              {documents.length} {documents.length === 1 ? 'document' : 'documents'} indexed
            </span>
          </div>
        )}
      </div>

      {/* ── Grid: Upload & Document Library ───────────────────────── */}
      <div className="kb-grid">
        {/* Left: Upload Dropzone */}
        <div className="kb-card">
          <div className="kb-card-header">
            <h3>Upload New Document</h3>
            <span className="kb-tag">Max 10 MB</span>
          </div>
          <p className="kb-card-desc">
            Supports PDF, DOCX, TXT, and Markdown files. Uploading automatically extracts key persona positioning and syncs vector embeddings.
          </p>

          <input
            type="file"
            ref={fileInputRef}
            style={{ display: 'none' }}
            accept=".pdf,.docx,.txt,.md"
            onChange={e => {
              if (e.target.files && e.target.files[0]) {
                handleFileSelected(e.target.files[0])
              }
            }}
          />

          <div
            className="kb-dropzone"
            onClick={() => fileInputRef.current?.click()}
            onDragOver={e => e.preventDefault()}
            onDrop={e => {
              e.preventDefault()
              if (e.dataTransfer.files && e.dataTransfer.files[0]) {
                handleFileSelected(e.dataTransfer.files[0])
              }
            }}
          >
            <div className="kb-dropzone-icon">
              <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                <polyline points="17 8 12 3 7 8" />
                <line x1="12" y1="3" x2="12" y2="15" />
              </svg>
            </div>
            <span className="kb-dropzone-title">Click or drag & drop files here</span>
            <span className="kb-dropzone-formats">PDF, DOCX, TXT, or MD (up to 10 MB)</span>
            <button type="button" className="btn-outline btn-sm" style={{ marginTop: '12px' }}>
              Browse File
            </button>
          </div>
        </div>

        {/* Right: Ingested Documents Library */}
        <div className="kb-card">
          <div className="kb-card-header">
            <h3>Document Library</h3>
            <button className="btn-icon" onClick={() => fetchDocs(selectedCompany)} title="Refresh library">
              ↻
            </button>
          </div>
          <p className="kb-card-desc">
            These documents are currently active in <strong>{selectedCompany}</strong>'s RAG pipeline.
          </p>

          {loadingDocs ? (
            <div className="kb-loading-state">
              <span>Loading documents library…</span>
            </div>
          ) : documents.length === 0 ? (
            <div className="kb-empty-state">
              <p>No documents uploaded yet for <strong>{selectedCompany}</strong>.</p>
              <small>Upload a PDF, DOCX, or TXT file to populate this knowledge base.</small>
            </div>
          ) : (
            <div className="kb-table-wrap">
              <table className="kb-table">
                <thead>
                  <tr>
                    <th>Document</th>
                    <th>Size</th>
                    <th>Ingested</th>
                    <th style={{ textAlign: 'right' }}>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {documents.map((doc, idx) => (
                    <tr key={idx}>
                      <td>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                          <span style={{ fontSize: '15px' }}>📄</span>
                          <strong className="kb-filename">{doc.filename}</strong>
                        </div>
                      </td>
                      <td style={{ fontFamily: 'monospace', fontSize: '12px', color: 'var(--text-2)' }}>
                        {formatFileSize(doc.size_bytes)}
                      </td>
                      <td style={{ fontSize: '12px', color: 'var(--text-3)' }}>
                        {formatDate(doc.last_modified)}
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        <button
                          className="kb-delete-btn"
                          disabled={deletingFile === doc.filename}
                          onClick={() => handleDeleteDoc(doc.filename)}
                          title="Delete from knowledge base"
                        >
                          {deletingFile === doc.filename ? 'Deleting…' : 'Delete'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* ── Ingestion Progress Modal ───────────────────────────────── */}
      {showIngestionModal && (
        <div className="kb-modal-backdrop">
          <div className="kb-modal-content">
            <div className="kb-modal-header">
              <h3>Ingesting Document</h3>
              {(!uploading || ingestionStep === 5 || ingestionStep === -1) && (
                <button className="btn-icon" onClick={() => setShowIngestionModal(false)}>✕</button>
              )}
            </div>

            <p className="kb-modal-sub">
              Synchronizing vector embeddings and extracting persona parameters.
            </p>

            <div className="kb-steps-list">
              <div className={`kb-step-item ${ingestionStep >= 1 ? 'active' : ''}`}>
                <span className="kb-step-dot">{ingestionStep > 1 ? '✓' : '1'}</span>
                <span>Uploading raw document to S3 storage</span>
              </div>
              <div className={`kb-step-item ${ingestionStep >= 2 ? 'active' : ''}`}>
                <span className="kb-step-dot">{ingestionStep > 2 ? '✓' : '2'}</span>
                <span>Extracting text & splitting into chunks</span>
              </div>
              <div className={`kb-step-item ${ingestionStep >= 3 ? 'active' : ''}`}>
                <span className="kb-step-dot">{ingestionStep > 3 ? '✓' : '3'}</span>
                <span>Generating Titan Embeddings & Updating FAISS Index</span>
              </div>
              <div className={`kb-step-item ${ingestionStep >= 4 ? 'active' : ''}`}>
                <span className="kb-step-dot">{ingestionStep > 4 ? '✓' : '4'}</span>
                <span>Syncing AWS Bedrock Knowledge Base</span>
              </div>
              <div className={`kb-step-item ${ingestionStep >= 5 ? 'active' : ''}`}>
                <span className="kb-step-dot">{ingestionStep >= 5 ? '✓' : '5'}</span>
                <span>Extracting Persona Fields via LLM</span>
              </div>
            </div>

            <div className={`kb-log-box ${ingestionStep === -1 ? 'error' : ''}`}>
              {ingestionLog}
            </div>

            {(ingestionStep === 5 || ingestionStep === -1) && (
              <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: '16px' }}>
                <button className="btn-primary" onClick={() => setShowIngestionModal(false)}>
                  Done
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
