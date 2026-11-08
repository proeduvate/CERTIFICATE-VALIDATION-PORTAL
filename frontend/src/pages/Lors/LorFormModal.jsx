import { useEffect, useState, useRef } from 'react';
import { toPng } from 'html-to-image';
import Button from '../../components/ui/Button';
import Modal from '../../components/ui/Modal';
import { Input } from '../../components/ui/Field';
import { Alert } from '../../components/ui/Display';
import { useToast } from '../../components/ui/Toast';
import { createLor } from '../../services/lors';
import { getIntern } from '../../services/interns';
import InternPicker from '../../components/InternPicker';
import OfficialLor, {
    getDefaultLorParagraphs,
    formatLorIssueDate,
} from '../../components/OfficialLor';

/**
 * Issue an official Letter of Recommendation (LOR) for an intern.
 * Same seamless workflow as the completion certificate, matching sample_lor.jpg.
 */
export default function LorFormModal({ initialInternId = null, onClose, onSaved }) {
    const toast = useToast();
    const [form, setForm] = useState({
        intern_id: initialInternId ? String(initialInternId) : '',
        issue_date: new Date().toISOString().slice(0, 10),
        reference_number: '',
    });

    const [selectedIntern, setSelectedIntern] = useState(null);
    const [selectedInternOption, setSelectedInternOption] = useState(null);
    const [loadingIntern, setLoadingIntern] = useState(false);
    const [saving, setSaving] = useState(false);
    const [formError, setFormError] = useState('');
    const [errors, setErrors] = useState({});

    // Editable content state
    const [showEditFields, setShowEditFields] = useState(false);
    const [salutation, setSalutation] = useState('To Whom It May Concern,');
    const [paragraph1, setParagraph1] = useState('');
    const [paragraph2, setParagraph2] = useState('');
    const [paragraph3, setParagraph3] = useState('');
    const [paragraph4, setParagraph4] = useState('');

    const previewContainerRef = useRef(null);

    // Load intern profile when intern_id changes
    useEffect(() => {
        if (!form.intern_id) {
            setSelectedIntern(null);
            return;
        }

        let isCancelled = false;
        setLoadingIntern(true);

        getIntern(form.intern_id)
            .then((data) => {
                if (!isCancelled) {
                    setSelectedIntern(data);
                    const identity = data?.identity_details || {};
                    const info = data?.internship_information || {};

                    // Generate default reference number PRO/INT/LOR/XXX
                    const num = String(form.intern_id).padStart(3, '0');
                    const defaultRef = `PRO/INT/LOR/${num}`;
                    setForm((prev) => ({
                        ...prev,
                        reference_number: prev.reference_number || defaultRef,
                    }));

                    // Populate default paragraphs
                    const defaults = getDefaultLorParagraphs({
                        internName: identity.name,
                        domain: info.domain || info.internship_role,
                        startDate: info.start_date,
                        endDate: info.end_date,
                    });
                    setSalutation(defaults.salutation);
                    setParagraph1(defaults.paragraph1);
                    setParagraph2(defaults.paragraph2);
                    setParagraph3(defaults.paragraph3);
                    setParagraph4(defaults.paragraph4);
                }
            })
            .catch(() => {
                if (!isCancelled) {
                    setSelectedIntern(null);
                }
            })
            .finally(() => {
                if (!isCancelled) {
                    setLoadingIntern(false);
                }
            });

        return () => {
            isCancelled = true;
        };
    }, [form.intern_id]);

    const handleSubmit = async (event) => {
        event.preventDefault();
        setFormError('');

        const next = {};
        if (!form.intern_id) next.intern_id = 'Please choose an intern';
        if (!form.issue_date) next.issue_date = 'An issue date is required';

        setErrors(next);
        if (Object.keys(next).length > 0) return;

        setSaving(true);

        try {
            // Capture high-res canvas if preview is rendered
            let imageDataUrl = null;
            const cardEl = previewContainerRef.current?.querySelector('.official-lor-card');
            if (cardEl) {
                try {
                    imageDataUrl = await toPng(cardEl, {
                        pixelRatio: 2.5,
                        cacheBust: true,
                    });
                } catch (captureErr) {
                    console.warn('Could not capture preview canvas:', captureErr);
                }
            }

            const created = await createLor({
                intern_id: Number(form.intern_id),
                issue_date: form.issue_date,
                reference_number: form.reference_number || undefined,
                salutation,
                paragraph1,
                paragraph2,
                paragraph3,
                paragraph4,
                image_data_url: imageDataUrl,
            });

            toast.success(
                'Letter of Recommendation Issued',
                `Reference ${created?.reference_number || form.reference_number} issued for ${selectedIntern?.identity_details?.name || 'intern'}.`,
            );
            onSaved();
        } catch (error) {
            setFormError(error?.message ?? 'Could not issue Letter of Recommendation.');
        } finally {
            setSaving(false);
        }
    };

    const identity = selectedIntern?.identity_details || {};
    const info = selectedIntern?.internship_information || {};

    const computedRefNumber =
        form.reference_number ||
        (form.intern_id ? `PRO/INT/LOR/${String(form.intern_id).padStart(3, '0')}` : 'PRO/INT/LOR/001');

    return (
        <Modal
            open
            onClose={onClose}
            size="lg"
            title="Issue Official Letter of Recommendation (LOR)"
            description="Replicates ProEduvate's official recommendation letter template with customizable paragraphs and dynamic intern details."
            closeOnBackdrop={false}
            footer={
                <>
                    <Button variant="ghost" onClick={onClose} disabled={saving}>
                        Cancel
                    </Button>
                    <Button
                        variant="primary"
                        icon="scroll"
                        loading={saving}
                        onClick={handleSubmit}
                        disabled={!form.intern_id || loadingIntern}
                    >
                        Issue Recommendation Letter
                    </Button>
                </>
            }
        >
            <form onSubmit={handleSubmit} noValidate className="form-grid">
                {formError && (
                    <Alert variant="danger" className="form-grid__full">
                        {formError}
                    </Alert>
                )}

                <div className="form-grid__full">
                    <InternPicker
                        value={form.intern_id}
                        onChange={(value, option) => {
                            setForm((f) => ({ ...f, intern_id: value }));
                            setSelectedInternOption(option);
                            setErrors((e) => ({ ...e, intern_id: undefined }));
                            setFormError('');
                        }}
                        onlyCompleted={true}
                        error={errors.intern_id}
                        required
                        hint="Search interns who have completed their internship to generate their recommendation letter."
                    />
                </div>

                <Input
                    label="Issue Date"
                    type="date"
                    value={form.issue_date}
                    onChange={(event) => {
                        setForm((f) => ({ ...f, issue_date: event.target.value }));
                        setErrors((e) => ({ ...e, issue_date: undefined }));
                    }}
                    error={errors.issue_date}
                    required
                />

                <Input
                    label="Reference Number"
                    value={form.reference_number}
                    onChange={(event) =>
                        setForm((f) => ({ ...f, reference_number: event.target.value }))
                    }
                    placeholder="PRO/INT/LOR/001"
                    hint="Auto-formatted reference number matching PRO/INT/LOR/XXX"
                />

                {form.intern_id && (
                    <div className="form-grid__full" style={{ marginTop: '0.5rem' }}>
                        <div
                            style={{
                                display: 'flex',
                                justifyContent: 'space-between',
                                alignItems: 'center',
                                marginBottom: '0.75rem',
                            }}
                        >
                            <h4
                                style={{
                                    margin: 0,
                                    fontWeight: 600,
                                    color: 'var(--text-main, #0f172a)',
                                }}
                            >
                                Letter Content & Preview
                            </h4>
                            <Button
                                size="sm"
                                variant={showEditFields ? 'primary' : 'secondary'}
                                icon={showEditFields ? 'check' : 'edit'}
                                onClick={() => setShowEditFields(!showEditFields)}
                            >
                                {showEditFields ? 'Hide Text Editor' : 'Edit Recommendation Text'}
                            </Button>
                        </div>

                        {showEditFields && (
                            <div
                                style={{
                                    padding: '1rem',
                                    marginBottom: '1rem',
                                    background: 'var(--bg-sunken, #f8fafc)',
                                    borderRadius: 'var(--radius-md, 0.5rem)',
                                    border: '1px solid var(--border-subtle, #e2e8f0)',
                                    display: 'flex',
                                    flexDirection: 'column',
                                    gap: '0.75rem',
                                }}
                            >
                                <div>
                                    <label
                                        style={{
                                            display: 'block',
                                            fontSize: '0.82rem',
                                            fontWeight: 600,
                                            marginBottom: '0.25rem',
                                        }}
                                    >
                                        Salutation
                                    </label>
                                    <input
                                        type="text"
                                        className="input"
                                        value={salutation}
                                        onChange={(e) => setSalutation(e.target.value)}
                                    />
                                </div>
                                <div>
                                    <label
                                        style={{
                                            display: 'block',
                                            fontSize: '0.82rem',
                                            fontWeight: 600,
                                            marginBottom: '0.25rem',
                                        }}
                                    >
                                        Paragraph 1 (Supports **bold**)
                                    </label>
                                    <textarea
                                        className="input"
                                        rows={3}
                                        value={paragraph1}
                                        onChange={(e) => setParagraph1(e.target.value)}
                                    />
                                </div>
                                <div>
                                    <label
                                        style={{
                                            display: 'block',
                                            fontSize: '0.82rem',
                                            fontWeight: 600,
                                            marginBottom: '0.25rem',
                                        }}
                                    >
                                        Paragraph 2
                                    </label>
                                    <textarea
                                        className="input"
                                        rows={3}
                                        value={paragraph2}
                                        onChange={(e) => setParagraph2(e.target.value)}
                                    />
                                </div>
                                <div>
                                    <label
                                        style={{
                                            display: 'block',
                                            fontSize: '0.82rem',
                                            fontWeight: 600,
                                            marginBottom: '0.25rem',
                                        }}
                                    >
                                        Paragraph 3
                                    </label>
                                    <textarea
                                        className="input"
                                        rows={3}
                                        value={paragraph3}
                                        onChange={(e) => setParagraph3(e.target.value)}
                                    />
                                </div>
                                <div>
                                    <label
                                        style={{
                                            display: 'block',
                                            fontSize: '0.82rem',
                                            fontWeight: 600,
                                            marginBottom: '0.25rem',
                                        }}
                                    >
                                        Paragraph 4
                                    </label>
                                    <textarea
                                        className="input"
                                        rows={3}
                                        value={paragraph4}
                                        onChange={(e) => setParagraph4(e.target.value)}
                                    />
                                </div>
                            </div>
                        )}

                        <div ref={previewContainerRef}>
                            {loadingIntern ? (
                                <div
                                    style={{
                                        padding: '2rem',
                                        textAlign: 'center',
                                        color: 'var(--text-muted, #64748b)',
                                    }}
                                >
                                    Loading intern details...
                                </div>
                            ) : selectedIntern ? (
                                <OfficialLor
                                    internName={identity.name}
                                    domain={info.domain || info.internship_role}
                                    startDate={info.start_date}
                                    endDate={info.end_date}
                                    referenceNumber={computedRefNumber}
                                    issueDate={form.issue_date}
                                    internIdCode={identity.intern_id}
                                    salutation={salutation}
                                    paragraph1={paragraph1}
                                    paragraph2={paragraph2}
                                    paragraph3={paragraph3}
                                    paragraph4={paragraph4}
                                    compact
                                />
                            ) : (
                                <Alert variant="warning">
                                    Could not load intern details for preview.
                                </Alert>
                            )}
                        </div>
                    </div>
                )}

                <button type="submit" className="visually-hidden">
                    Issue LOR
                </button>
            </form>
        </Modal>
    );
}
