import { useCallback, useEffect, useState } from 'react';
import api from '../api';
import { BookOpen, PlusCircle, Upload, Plus, Trash2, Save, Pencil } from 'lucide-react';
import Sidebar from '../components/Sidebar';
import { ConfirmDialog, StatusChip } from '../components/admin/AdminUi';

const emptyReference = {
  author: '',
  year: '',
  title: '',
  publication: '',
  url: '',
  doi: '',
};

const emptyForm = {
  title: '',
  summary: '',
  body: '',
  type: 'article',
  category: '',
  media_url: '',
  language: 'en',
  author_display: 'BEGANI Editorial Team',
  image_alt: '',
};

function getErrorMessage(error) {
  const data = error.response?.data;
  if (typeof data === 'string') return data;
  if (typeof data?.detail === 'string') return data.detail;
  if (data && typeof data === 'object') {
    const messages = Object.values(data).flat().filter((message) => typeof message === 'string');
    if (messages.length) return messages.join(' ');
  }
  return 'Could not save the resource. Please try again.';
}

export default function AdminResources() {
  const [formData, setFormData] = useState(emptyForm);
  const [coverImage, setCoverImage] = useState(null);
  const [videoFile, setVideoFile] = useState(null);
  const [audioFile, setAudioFile] = useState(null);
  const [references, setReferences] = useState([]);
  
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [items, setItems] = useState([]);
  const [busyId, setBusyId] = useState(null);
  const [editing, setEditing] = useState(null); // the resource being edited, or null when creating
  const [deleting, setDeleting] = useState(null);
  const [deleteError, setDeleteError] = useState('');

  const loadItems = useCallback(() => {
    api.get('/api/resources/admin/')
      .then(({ data }) => setItems(Array.isArray(data) ? data : data.results || []))
      .catch(() => { /* the form still works without the list */ });
  }, []);

  useEffect(() => { loadItems(); }, [loadItems]);

  const changeStatus = async (item, action) => {
    setBusyId(item.id);
    setError('');
    setNotice('');
    try {
      await api.post(`/api/resources/admin/${item.id}/${action}/`);
      setNotice(action === 'publish' ? 'Resource published. Students can now find it in Resources.' : 'Resource unpublished. Students no longer see it.');
      loadItems();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusyId(null);
    }
  };

  const resetForm = () => {
    setFormData(emptyForm);
    setCoverImage(null);
    setVideoFile(null);
    setAudioFile(null);
    setReferences([]);
  };

  const startEdit = (item) => {
    setEditing(item);
    setError('');
    setNotice('');
    setFormData({
      title: item.title || '', summary: item.summary || '', body: item.body || '', type: item.type || 'article',
      category: item.category_name || '', media_url: item.media_url || '', language: item.language || 'en',
      author_display: item.author_display || 'BEGANI Editorial Team', image_alt: item.image_alt || '',
    });
    setCoverImage(null);
    setVideoFile(null);
    setAudioFile(null);
    setReferences((item.references || []).map((ref) => ({
      author: ref.author || '', year: ref.year ?? '', title: ref.title || '', publication: ref.publication || '', url: ref.url || '', doi: ref.doi || '',
    })));
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const cancelEdit = () => {
    setEditing(null);
    resetForm();
    setError('');
  };

  const confirmDelete = async () => {
    setBusyId(deleting.id);
    setDeleteError('');
    try {
      await api.delete(`/api/resources/admin/${deleting.id}/`);
      setNotice(`“${deleting.title}” was deleted.`);
      if (editing?.id === deleting.id) cancelEdit();
      setDeleting(null);
      loadItems();
    } catch (requestError) {
      setDeleteError(getErrorMessage(requestError));
    } finally {
      setBusyId(null);
    }
  };

  const updateField = (event) => {
    setFormData((current) => ({ ...current, [event.target.name]: event.target.value }));
    setError('');
    setNotice('');
  };

  const handleImageChange = (event) => {
    if (event.target.files && event.target.files[0]) setCoverImage(event.target.files[0]);
  };

  const handleVideoChange = (event) => {
    if (event.target.files && event.target.files[0]) setVideoFile(event.target.files[0]);
  };

  const handleAudioChange = (event) => {
    if (event.target.files && event.target.files[0]) setAudioFile(event.target.files[0]);
  };

  const addReference = () => {
    setReferences([...references, { ...emptyReference }]);
  };

  const removeReference = (index) => {
    setReferences(references.filter((_, i) => i !== index));
  };

  const updateReference = (index, field, value) => {
    const newRefs = [...references];
    newRefs[index][field] = value;
    setReferences(newRefs);
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    const asDraft = editing ? editing.status !== 'published' : event.nativeEvent.submitter?.value === 'draft';
    if (saving) return;
    
    // Frontend validation matching backend (a draft can be incomplete, except for a title and topic)
    if (asDraft) {
      if (!formData.title.trim() || !formData.category.trim()) {
        setError('Add a title and a topic before saving a draft.');
        return;
      }
    } else if (formData.type === 'article' || formData.type === 'guide') {
      if (!formData.body.trim()) {
        setError('Article body is required.');
        return;
      }
    } else if (formData.type === 'audio' || formData.type === 'video') {
      if (!formData.media_url.trim() && !videoFile && !audioFile) {
        setError('Media URL or file upload is required for audio/video resources.');
        return;
      }
    }
    
    if (coverImage && !formData.image_alt.trim()) {
      setError('Alt text is required when a cover image is provided.');
      return;
    }

    setSaving(true);
    setError('');
    setNotice('');

    const payload = new FormData();
    if (!editing) payload.append('save_as', asDraft ? 'draft' : 'publish');
    
    // 1. Append basic text fields
    Object.keys(formData).forEach(key => {
      payload.append(key, formData[key]);
    });

    // 2. Append files
    if (coverImage) payload.append('cover_image', coverImage);
    if (videoFile) payload.append('video_file', videoFile);
    if (audioFile) payload.append('audio_file', audioFile);

    // 3. Append References correctly for Django REST Framework
    const cleanRefs = references.filter(r => r.author.trim() !== '' && r.title.trim() !== '');
    if (editing && cleanRefs.length === 0) payload.append('clear_references', 'true');
    cleanRefs.forEach((ref, index) => {
      payload.append(`references[${index}]author`, ref.author);
      payload.append(`references[${index}]year`, ref.year || new Date().getFullYear());
      payload.append(`references[${index}]title`, ref.title);
      payload.append(`references[${index}]publication`, ref.publication);
      payload.append(`references[${index}]url`, ref.url);
      payload.append(`references[${index}]doi`, ref.doi);
      payload.append(`references[${index}]order`, index);
    });

    try {
      if (editing) {
        await api.patch(`/api/resources/admin/${editing.id}/`, payload, { headers: { 'Content-Type': 'multipart/form-data' } });
        setNotice('Changes saved.');
        setEditing(null);
      } else {
        await api.post('/api/resources/admin/create/', payload, {
          headers: {
            'Content-Type': 'multipart/form-data',
          },
        });
        setNotice(asDraft ? 'Draft saved. Students cannot see it until you publish it.' : 'Resource published. Students can now find it in Resources.');
      }
      resetForm();
      loadItems();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="app-shell">
      <Sidebar />
      <main className="page-content admin-content-page admin-content-page-wide">
        <header className="page-heading">
          <div className="eyebrow"><BookOpen size={16} /> Content management</div>
          <h1>Manage Resources</h1>
          <p>Create wellbeing articles, guides, audio, or video resources for students.</p>
        </header>

        <section className="panel admin-content-panel">
          <h2>{editing ? <Pencil size={20} /> : <PlusCircle size={20} />} {editing ? 'Edit resource' : 'Create a resource'}</h2>
          <p className="muted-copy">
            {editing
              ? `You are editing “${editing.title}”. Leave file fields empty to keep the current files.`
              : 'Published resources appear in the student library immediately.'}
          </p>
          
          <form className="admin-content-form" onSubmit={handleSubmit}>
            <label className="admin-form-field">
              <span>Title</span>
              <input name="title" value={formData.title} onChange={updateField} maxLength={200} required />
            </label>

            <div className="admin-form-grid">
              <label className="admin-form-field">
                <span>Category</span>
                <input name="category" value={formData.category} onChange={updateField} maxLength={100} placeholder="e.g. Exam stress" required />
              </label>
              <label className="admin-form-field">
                <span>Author Display</span>
                <input name="author_display" value={formData.author_display} onChange={updateField} maxLength={100} required />
              </label>
            </div>

            <label className="admin-form-field">
              <span>Summary</span>
              <textarea name="summary" value={formData.summary} onChange={updateField} rows="3" required />
            </label>

            <div className="admin-form-grid">
              <label className="admin-form-field">
                <span>Cover Image</span>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <input type="file" accept="image/png, image/jpeg, image/webp" onChange={handleImageChange} />
                  <Upload size={16} className="text-muted" />
                </div>
              </label>
              <label className="admin-form-field">
                <span>Image Alt Text</span>
                <input name="image_alt" value={formData.image_alt} onChange={updateField} maxLength={200} placeholder="Describe the image for accessibility" />
              </label>
            </div>

            <label className="admin-form-field">
              <span>Content</span>
              <textarea name="body" value={formData.body} onChange={updateField} rows="7" placeholder="Write the article or guide content." />
              <small>Enter text here or provide a media URL/upload below.</small>
            </label>

            <div className="admin-form-grid">
              <label className="admin-form-field">
                <span>Type</span>
                <select name="type" value={formData.type} onChange={updateField}>
                  <option value="article">Article</option>
                  <option value="guide">Guide</option>
                  <option value="audio">Audio</option>
                  <option value="video">Video</option>
                </select>
              </label>
              <label className="admin-form-field">
                <span>Language</span>
                <input name="language" value={formData.language} onChange={updateField} maxLength={10} required />
              </label>
            </div>

            <label className="admin-form-field">
              <span>Media URL <small>(optional)</small></span>
              <input name="media_url" type="url" value={formData.media_url} onChange={updateField} placeholder="https://" />
            </label>

            {(formData.type === 'video') && (
              <label className="admin-form-field">
                <span>Upload Video File <small>(Alternative to URL)</small></span>
                <input type="file" accept="video/*" onChange={handleVideoChange} />
              </label>
            )}

            {(formData.type === 'audio') && (
              <label className="admin-form-field">
                <span>Upload Audio File <small>(Alternative to URL)</small></span>
                <input type="file" accept="audio/*" onChange={handleAudioChange} />
              </label>
            )}

            <div className="admin-form-section" style={{ marginTop: '20px', borderTop: '1px solid #eee', paddingTop: '20px' }}>
              <h3 style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                Sources and references (APA 7)
                <button type="button" onClick={addReference} className="button-secondary" style={{ fontSize: '0.8rem', padding: '5px 10px', display: 'flex', alignItems: 'center', gap: '5px' }}>
                  <Plus size={14} /> Add reference
                </button>
              </h3>
              
              {references.map((ref, index) => (
                <div key={index} style={{ backgroundColor: '#f9f9f9', padding: '15px', borderRadius: '8px', marginBottom: '10px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <strong>Reference {index + 1}</strong>
                    <button type="button" onClick={() => removeReference(index)} style={{ background: 'none', border: 'none', color: 'red', cursor: 'pointer' }}>
                      <Trash2 size={16} />
                    </button>
                  </div>
                  <div className="admin-form-grid" style={{ marginTop: '10px' }}>
                    <label className="admin-form-field">
                      <span>Author(s)</span>
                      <input value={ref.author} onChange={(e) => updateReference(index, 'author', e.target.value)} />
                    </label>
                    <label className="admin-form-field">
                      <span>Year</span>
                      <input type="number" value={ref.year} onChange={(e) => updateReference(index, 'year', e.target.value)} />
                    </label>
                    <label className="admin-form-field">
                      <span>Title</span>
                      <input value={ref.title} onChange={(e) => updateReference(index, 'title', e.target.value)} />
                    </label>
                    <label className="admin-form-field">
                      <span>Publication</span>
                      <input value={ref.publication} onChange={(e) => updateReference(index, 'publication', e.target.value)} />
                    </label>
                    <label className="admin-form-field">
                      <span>URL</span>
                      <input type="url" value={ref.url} onChange={(e) => updateReference(index, 'url', e.target.value)} />
                    </label>
                    <label className="admin-form-field">
                      <span>DOI</span>
                      <input value={ref.doi} onChange={(e) => updateReference(index, 'doi', e.target.value)} />
                    </label>
                  </div>
                </div>
              ))}
            </div>

            {error && <p className="form-message error" role="alert">{error}</p>}
            {notice && <p className="form-message success" role="status">{notice}</p>}
            
            <div style={{ display: 'flex', gap: '10px', marginTop: '20px', flexWrap: 'wrap' }}>
              {editing ? (
                <>
                  <button className="button" type="submit" disabled={saving}><Save size={17} /> {saving ? 'Saving…' : 'Save changes'}</button>
                  <button className="text-button" type="button" onClick={cancelEdit} disabled={saving}>Cancel editing</button>
                </>
              ) : (
                <>
                  <button className="button-secondary button" type="submit" value="draft" formNoValidate disabled={saving}>
                    <Save size={17} /> Save draft
                  </button>
                  <button className="button" type="submit" value="publish" disabled={saving}>
                    <PlusCircle size={17} /> {saving ? 'Saving…' : 'Publish resource'}
                  </button>
                </>
              )}
            </div>
          </form>

          <div className="admin-drafts" style={{ marginTop: '32px' }}>
            <h2>All resources ({items.length})</h2>
            {items.length === 0 ? <p className="ap-empty">Nothing yet. Create the first resource above.</p> : (
              <ul className="ap-list" style={{ marginTop: 10 }}>
                {items.map((item) => (
                  <li key={item.id} className="ap-row">
                    <div className="ap-row-main">
                      <h3>{item.title} <StatusChip status={item.status} /></h3>
                      <p>{item.type} · {item.category_name}</p>
                    </div>
                    <div className="ap-row-actions">
                      <button type="button" className="button button-secondary ap-small" onClick={() => startEdit(item)}><Pencil size={14} /> Edit</button>
                      {item.status === 'published' ? (
                        <button type="button" className="button button-secondary ap-small" disabled={busyId === item.id} onClick={() => changeStatus(item, 'unpublish')}>Unpublish</button>
                      ) : (
                        <button type="button" className="button ap-small" disabled={busyId === item.id} onClick={() => changeStatus(item, 'publish')}>{busyId === item.id ? 'Publishing…' : 'Publish'}</button>
                      )}
                      <button type="button" className="text-button" onClick={() => { setDeleteError(''); setDeleting(item); }} aria-label={`Delete ${item.title}`}>Delete</button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>
      </main>

      {deleting && (
        <ConfirmDialog title="Delete this resource?" confirmLabel="Delete resource" danger busy={busyId === deleting.id} error={deleteError} onConfirm={confirmDelete} onClose={() => setDeleting(null)}>
          <p><strong>{deleting.title}</strong> will be removed for good, including any copies students saved. If you only want to hide it, use Unpublish instead.</p>
        </ConfirmDialog>
      )}
    </div>
  );
}