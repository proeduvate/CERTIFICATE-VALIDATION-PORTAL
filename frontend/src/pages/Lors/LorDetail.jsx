import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import Button from '../../components/ui/Button';
import Modal from '../../components/ui/Modal';
import Icon from '../../components/ui/Icon';
import {
    Alert,
    Badge,
    Card,
    CardBody,
    CardHeader,
    EmptyState,
    ErrorState,
    KeyValueList,
    LoadingBlock,
    MetaGrid,
} from '../../components/ui/Display';
import { Breadcrumbs } from '../../components/ui/Navigation';
import { useToast } from '../../components/ui/Toast';
import OfficialLor from '../../components/OfficialLor';
import { useAsync } from '../../hooks/useAsync';
import { useAuth } from '../../context/AuthContext';
import { getLor, updateLor, deleteLor, getLorDownloadUrl } from '../../services/lors';
import { getIntern } from '../../services/interns';
import { formatDate, orEmpty } from '../../lib/format';
import { APP } from '../../config';
import '../Certificates/certificates.css';

export default function LorDetail() {
    const { id } = useParams();
    const navigate = useNavigate();
    const toast = useToast();
    const { isAdmin } = useAuth();

    const [showDeleteModal, setShowDeleteModal] = useState(false);
    const [deleting, setDeleting] = useState(false);

    // Fetch LOR details by intern_id
    const { data, error, loading, reload } = useAsync(
        (signal) => getLor(id, { signal }),
        [id],
    );

    // Fetch Intern details
    const { data: internData } = useAsync(
        (signal) => (data?.intern_id ? getIntern(data.intern_id, { signal }) : Promise.resolve(null)),
        [data?.intern_id],
    );

    if (loading) return <LoadingBlock label="Loading recommendation letter…" />;

    if (error) {
        return error.status === 404 ? (
            <EmptyState
                icon="scroll"
                title="Letter of recommendation not found"
                message={`No LOR record found for intern #${id}.`}
                action={
                    <Button
                        to="/dashboard/lor"
                        variant="primary"
                        icon="arrowLeft"
                    >
                        Back to letters of recommendation
                    </Button>
                }
            />
        ) : (
            <ErrorState error={error} onRetry={reload} />
        );
    }

    const identity = internData?.identity_details || {};
    const info = internData?.internship_information || {};

    const verifyCode = identity.intern_id || data?.reference_number || data?.intern_code;
    const verifyUrl = verifyCode
        ? `${window.location.origin}/verify/${encodeURIComponent(verifyCode)}`
        : null;

    const copyLink = async () => {
        if (!verifyUrl) return;

        try {
            await navigator.clipboard.writeText(verifyUrl);
            toast.success('Verification link copied');
        } catch {
            toast.error('Could not copy', 'Your browser blocked clipboard access.');
        }
    };

    const handleSaveContent = async (updatedFields) => {
        try {
            await updateLor(id, updatedFields);
            toast.success('LOR Updated', 'Custom text saved successfully.');
            reload();
        } catch (err) {
            toast.error('Update Failed', err?.message || 'Could not save text changes.');
        }
    };

    const displayRef = data?.reference_number || `PRO/INT/LOR/${String(id).padStart(3, '0')}`;

    return (
        <div className="page">
            <Breadcrumbs
                items={[
                    { label: 'Dashboard', to: '/dashboard' },
                    { label: 'Letters of Recommendation', to: '/dashboard/lor' },
                    { label: orEmpty(displayRef, 'LOR') },
                ]}
            />

            <header className="page__header">
                <div>
                    <h1 className="page__title mono">
                        {displayRef}
                    </h1>
                    <p className="page__subtitle">
                        Issued {formatDate(data?.issue_date)} · intern record{' '}
                        <span className="mono">{orEmpty(identity.intern_id || data?.intern_code || data?.intern_id)}</span>
                    </p>
                </div>

                <div className="page__actions">
                    <Button variant="secondary" icon="link" onClick={copyLink} disabled={!verifyUrl}>
                        Copy verification link
                    </Button>

                    {isAdmin && (
                        <Button
                            variant="danger"
                            icon="trash"
                            onClick={() => setShowDeleteModal(true)}
                        >
                            Delete LOR
                        </Button>
                    )}
                </div>
            </header>

            <div className="cert-detail-grid">
                <Card>
                    <CardHeader
                        title="Official Letter of Recommendation"
                        icon="scroll"
                        action={
                            data?.is_frozen ? (
                                <Badge variant="success" dot>
                                    Frozen Official Document
                                </Badge>
                            ) : (
                                <Badge variant="primary" dot>
                                    Editable Template
                                </Badge>
                            )
                        }
                    />

                    <CardBody>
                        <OfficialLor
                            internId={data?.intern_id || Number(id)}
                            internName={data?.recipient_name || identity.name || data?.intern_name}
                            domain={info.domain || info.internship_role || data?.domain}
                            startDate={info.start_date || data?.start_date}
                            endDate={info.end_date || data?.end_date}
                            referenceNumber={data?.reference_number}
                            issueDate={data?.issue_date}
                            internIdCode={identity.intern_id || data?.intern_code}
                            salutation={data?.salutation}
                            paragraph1={data?.paragraph1}
                            paragraph2={data?.paragraph2}
                            paragraph3={data?.paragraph3}
                            paragraph4={data?.paragraph4}
                            isFrozen={Boolean(data?.is_frozen)}
                            showControls
                            showFreezeControl={isAdmin}
                            allowInlineEdit={isAdmin}
                            onFreezeChange={reload}
                            onSaveContent={handleSaveContent}
                            downloadUrl={getLorDownloadUrl(data?.intern_id || id)}
                        />

                        {data?.is_frozen ? (
                            <Alert variant="success" className="cert-detail__note">
                                This Letter of Recommendation is frozen and locked as an official ProEduvate letter. Any downloads will serve this exact frozen letterhead.
                            </Alert>
                        ) : (
                            <Alert variant="info" className="cert-detail__note">
                                ProEduvate&apos;s official Letter of Recommendation template is dynamically aligned to the intern&apos;s verified record. You can customize paragraphs using &quot;Edit Text&quot; and lock it via &quot;Freeze LOR&quot;.
                            </Alert>
                        )}
                    </CardBody>
                </Card>

                <div className="cert-detail-side">
                    <Card>
                        <CardHeader title="Record" icon="fileText" />
                        <CardBody>
                            <KeyValueList
                                items={[
                                    {
                                        key: 'Intern name',
                                        value: data?.recipient_name || identity.name || data?.intern_name || '—',
                                    },
                                    {
                                        key: 'Reference No.',
                                        value: (
                                            <span className="mono">
                                                {displayRef}
                                            </span>
                                        ),
                                    },
                                    {
                                        key: 'Issue date',
                                        value: formatDate(data?.issue_date),
                                    },
                                    {
                                        key: 'Intern ID',
                                        value: identity.intern_id || data?.intern_code ? (
                                            <a
                                                href={`/dashboard/interns/${data.intern_id}`}
                                                className="external-value"
                                            >
                                                <span className="mono">
                                                    {identity.intern_id || data.intern_code}
                                                </span>
                                                <Icon name="arrowRight" size={13} />
                                            </a>
                                        ) : (
                                            '—'
                                        ),
                                    },
                                    {
                                        key: 'Internship domain',
                                        value: info.domain || info.internship_role || data?.domain || '—',
                                    },
                                    {
                                        key: 'Internship period',
                                        value: (info.start_date || data?.start_date) && (info.end_date || data?.end_date) ? (
                                            <div>
                                                <div>
                                                    {formatDate(info.start_date || data?.start_date)} – {formatDate(info.end_date || data?.end_date)}
                                                </div>
                                                {info.is_extended && (
                                                    <Badge variant="warning" dot style={{ fontSize: '0.7rem', marginTop: '2px' }}>
                                                        Extended
                                                    </Badge>
                                                )}
                                            </div>
                                        ) : '—',
                                    },
                                    {
                                        key: 'Issued by',
                                        value: `${APP.name} Academic Board`,
                                    },
                                ]}
                            />
                        </CardBody>
                    </Card>

                    <Card>
                        <CardHeader title="Share & verify" icon="link" />
                        <CardBody>
                            <p className="cert-detail__hint">
                                Anyone holding this link can verify the intern record and recommendation letter.
                            </p>

                            <div className="cert-detail__link">
                                <input
                                    className="input mono"
                                    readOnly
                                    value={verifyUrl ?? 'No reference number assigned'}
                                    aria-label="Verification link"
                                    onFocus={(event) => event.target.select()}
                                />
                                <Button
                                    variant="secondary"
                                    icon="copy"
                                    iconOnly
                                    onClick={copyLink}
                                    disabled={!verifyUrl}
                                    aria-label="Copy verification link"
                                />
                            </div>

                            {verifyUrl && (
                                <Button
                                    href={verifyUrl}
                                    target="_blank"
                                    rel="noreferrer"
                                    variant="outline"
                                    icon="externalLink"
                                    block
                                    className="cert-detail__open"
                                >
                                    Open public verification page
                                </Button>
                            )}
                        </CardBody>
                    </Card>

                    <Card>
                        <CardHeader title="Metadata" icon="shield" />
                        <CardBody>
                            <MetaGrid
                                items={[
                                    { key: 'Record id', value: orEmpty(data?.id) },
                                    {
                                        key: 'Document state',
                                        value: data?.is_frozen ? 'Frozen Official' : 'Dynamic Draft',
                                    },
                                    {
                                        key: 'Template font',
                                        value: 'Cambria Serif (Official)',
                                    },
                                    {
                                        key: 'QR code',
                                        value: 'Dynamic Verification QR',
                                    },
                                ]}
                            />
                        </CardBody>
                    </Card>
                </div>
            </div>

            {showDeleteModal && (
                <Modal
                    open
                    onClose={() => setShowDeleteModal(false)}
                    title="Delete Letter of Recommendation"
                    description={`Are you sure you want to revoke and delete the Letter of Recommendation for ${identity.name || data?.intern_name || 'this intern'} (${displayRef})?`}
                    footer={
                        <>
                            <Button variant="ghost" onClick={() => setShowDeleteModal(false)} disabled={deleting}>
                                Cancel
                            </Button>
                            <Button
                                variant="danger"
                                icon="trash"
                                loading={deleting}
                                onClick={async () => {
                                    setDeleting(true);
                                    try {
                                        await deleteLor(id);
                                        toast.success('LOR Deleted', `Letter of recommendation was deleted.`);
                                        navigate('/dashboard/lor');
                                    } catch (err) {
                                        toast.error('Deletion Failed', err?.message || 'Could not delete LOR.');
                                        setDeleting(false);
                                    }
                                }}
                            >
                                Delete LOR
                            </Button>
                        </>
                    }
                />
            )}
        </div>
    );
}
