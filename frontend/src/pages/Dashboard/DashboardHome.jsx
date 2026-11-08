import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Button from '../../components/ui/Button';
import Icon from '../../components/ui/Icon';
import Modal from '../../components/ui/Modal';
import { useToast } from '../../components/ui/Toast';
import {
    Alert,
    Avatar,
    Badge,
    Card,
    CardBody,
    CardHeader,
    EmptyState,
    ErrorState,
    Progress,
    Skeleton,
    StatCard,
    StatusBadge,
} from '../../components/ui/Display';
import { DonutChart, LineChart } from '../../components/ui/Charts';
import { useAsync } from '../../hooks/useAsync';
import { useAuth } from '../../context/AuthContext';
import { getDashboardSummary } from '../../services/dashboard';
import { listInterns, completeIntern, terminateIntern, skipLorForIntern, unskipLorForIntern } from '../../services/interns';
import { getOnboardingStats } from '../../services/onboarding';
import { formatDate, formatNumber, orEmpty } from '../../lib/format';
import cn from '../../lib/cn';
import ExtendInternModal from '../Interns/ExtendInternModal';
import CertificateFormModal from '../Certificates/CertificateFormModal';
import LorFormModal from '../Lors/LorFormModal';
import VerifyInternModal from '../Interns/VerifyInternModal';
import LorViewerModal from '../Lors/LorViewerModal';
import './dashboard.css';

function formatDaysOverdue(endDateStr) {
    if (!endDateStr) return '';
    const end = new Date(endDateStr);
    const now = new Date();
    const diffMs = now.setHours(0, 0, 0, 0) - end.setHours(0, 0, 0, 0);
    const diffDays = Math.floor(diffMs / (1000 * 60 * 60 * 24));
    if (diffDays <= 0) return 'Tenure ends today';
    if (diffDays === 1) return 'Overdue by 1 day';
    return `Overdue by ${diffDays} days`;
}

/**
 * Workspace overview.
 *
 * Every number here now comes from the API. The previous dashboard hardcoded
 * its metrics (248 / 178 / 70 / 198), drew a twelve-month line chart from a
 * fixed SVG path, and rendered a donut whose four segments and percentages
 * were literal constants — none of it reflected the data.
 */
export default function DashboardHome() {
    const navigate = useNavigate();
    const toast = useToast();
    const { user, isAdmin } = useAuth();

    const [actionTab, setActionTab] = useState('tenure'); // 'tenure' | 'collect' | 'submitted' | 'verify'
    const [extendingIntern, setExtendingIntern] = useState(null);
    const [terminatingIntern, setTerminatingIntern] = useState(null);
    const [terminatingLoading, setTerminatingLoading] = useState(false);
    const [completingId, setCompletingId] = useState(null);
    const [certInternId, setCertInternId] = useState(null);
    const [lorInternId, setLorInternId] = useState(null);
    const [verifyingIntern, setVerifyingIntern] = useState(null);
    const [viewingLorIntern, setViewingLorIntern] = useState(null);
    const [skippingLorId, setSkippingLorId] = useState(null);


    const summary = useAsync(
        (signal) => getDashboardSummary({ signal }),
        [],
        { enabled: isAdmin },
    );

    const onboardingStats = useAsync(
        (signal) => getOnboardingStats({ signal }),
        [],
        { enabled: isAdmin },
    );

    const interns = useAsync((signal) => listInterns({ signal }), []);

    const list = useMemo(
        () => (Array.isArray(interns.data) ? interns.data : []),
        [interns.data],
    );

    const today = useMemo(() => {
        const d = new Date();
        d.setHours(23, 59, 59, 999);
        return d;
    }, []);

    // 1. Internship tenure over interns (Admin must respond: Extend, Complete, Terminate)
    const tenureOverInterns = useMemo(() => {
        return list.filter((intern) => {
            const status = (intern.status || 'Active').toLowerCase();
            if (status === 'completed' || status === 'terminated') return false;
            if (!intern.end_date) return false;
            const end = new Date(intern.end_date);
            return !isNaN(end.getTime()) && end <= today;
        });
    }, [list, today]);

    // 2. Completed but waiting to send link to collect feedback and documents
    const pendingCollectionInterns = useMemo(() => {
        return list.filter((intern) => {
            const status = (intern.status || '').toLowerCase();
            if (status !== 'completed') return false;
            const sub = (intern.submission_status || '').toLowerCase();
            const hasDocs = Boolean(intern.intern_photo && intern.internship_document);
            return sub !== 'submitted' && !hasDocs;
        });
    }, [list]);

    // Helper to determine if an intern is ready to verify (has certificate and [has LOR or skipped LOR])
    const isReadyForVerification = (intern) => {
        const hasCert = Boolean(intern.has_certificate || intern.certificate);
        const hasLor = Boolean(intern.has_lor || intern.lor);
        const lorSkipped = Boolean(intern.lor_skipped);
        return hasCert && (hasLor || lorSkipped);
    };

    // 3. Completed internship and submitted the docs & feedback, but credentials not fully issued yet
    const submittedInterns = useMemo(() => {
        return list.filter((intern) => {
            const status = (intern.status || '').toLowerCase();
            if (status !== 'completed') return false;
            const sub = (intern.submission_status || '').toLowerCase();
            const hasDocs = Boolean(intern.intern_photo && intern.internship_document);
            if (sub !== 'submitted' && !hasDocs) return false;
            const verified = (intern.verification_status || '').toLowerCase() === 'verified';
            if (verified) return false;

            return !isReadyForVerification(intern);
        });
    }, [list]);

    // 4. Certificate issued interns ready to verify record
    const verifyInterns = useMemo(() => {
        return list.filter((intern) => {
            const status = (intern.status || '').toLowerCase();
            if (status !== 'completed') return false;
            const sub = (intern.submission_status || '').toLowerCase();
            const hasDocs = Boolean(intern.intern_photo && intern.internship_document);
            if (sub !== 'submitted' && !hasDocs) return false;
            const verified = (intern.verification_status || '').toLowerCase() === 'verified';
            if (verified) return false;

            return isReadyForVerification(intern);
        });
    }, [list]);

    const handleSkipLor = async (intern) => {
        setSkippingLorId(intern.id);
        try {
            await skipLorForIntern(intern.id);
            toast.success(
                'Moved to Verification',
                `${intern.name} marked for Certificate Only. Moved to "Verify Record" tab.`,
            );
            interns.reload();
            if (isAdmin) summary.reload();
        } catch (err) {
            toast.error('Could not move to verification', err?.message || 'Server error');
        } finally {
            setSkippingLorId(null);
        }
    };

    const handleUnskipLor = async (intern) => {
        setSkippingLorId(intern.id);
        try {
            await unskipLorForIntern(intern.id);
            toast.info(
                'Moved to Issue Credentials',
                `LOR requirement restored for ${intern.name}. Moved back to "Completed & Docs Submitted" tab.`,
            );
            interns.reload();
            if (isAdmin) summary.reload();
        } catch (err) {
            toast.error('Could not update LOR requirement', err?.message || 'Server error');
        } finally {
            setSkippingLorId(null);
        }
    };

    const handleStartVerify = (intern) => {
        if (!intern.has_certificate) {
            toast.error(
                'Cannot Verify Record',
                `No certificate has been issued for ${intern.name}. Please issue and freeze the certificate first.`,
            );
            return;
        }

        if (!intern.is_certificate_frozen) {
            toast.error(
                'Freeze Certificate First',
                `The issued certificate (${intern.certificate_number || 'Certificate'}) for ${intern.name} must be frozen before verification. Click "Freeze Cert" to freeze it.`,
            );
            return;
        }

        if (intern.has_lor && !intern.is_lor_frozen) {
            toast.error(
                'Freeze LOR First',
                `The issued Letter of Recommendation for ${intern.name} must be frozen before verification. Click "Freeze LOR" to freeze it.`,
            );
            return;
        }

        setVerifyingIntern(intern);
    };


    const handleMarkCompleted = async (intern) => {
        setCompletingId(intern.id);
        try {
            await completeIntern(intern.id);
            toast.success(
                'Internship Completed',
                `${intern.name}'s status marked completed. You can now send them the document collection link.`,
            );
            interns.reload();
            if (isAdmin) summary.reload();
        } catch (err) {
            toast.error('Could not complete internship', err?.message || 'Server error');
        } finally {
            setCompletingId(null);
        }
    };

    const handleConfirmTerminate = async () => {
        if (!terminatingIntern) return;
        setTerminatingLoading(true);
        try {
            await terminateIntern(terminatingIntern.id);
            toast.success(
                'Internship Terminated',
                `${terminatingIntern.name}'s internship status updated to Terminated.`,
            );
            setTerminatingIntern(null);
            interns.reload();
            if (isAdmin) summary.reload();
        } catch (err) {
            toast.error('Could not terminate internship', err?.message || 'Server error');
        } finally {
            setTerminatingLoading(false);
        }
    };

    const handleCopyLink = async (intern) => {
        const ref = intern.intern_id || intern.id;
        const link = `${window.location.origin}/submit-documents/${encodeURIComponent(ref)}`;
        try {
            await navigator.clipboard.writeText(link);
            toast.success(
                'Collection Link Copied',
                `Form link for ${intern.name} copied to clipboard! Send this link to collect documents.`,
            );
        } catch (err) {
            toast.error('Copy Failed', 'Please copy link manually.');
        }
    };

    // When the summary endpoint is unavailable (non-admin, or 403) we still
    // derive what we can from the intern list rather than showing nothing.
    const stats = useMemo(() => {
        if (summary.data) {
            return {
                total: summary.data.total_interns,
                active: summary.data.active_interns,
                inactive: summary.data.inactive_interns,
                completed: summary.data.completed_interns,
                pending: summary.data.pending_verification,
                certificates: summary.data.certificates_issued,
                derived: false,
            };
        }

        if (list.length === 0) return null;

        const by = (predicate) => list.filter(predicate).length;

        return {
            total: list.length,
            active: by((i) => i.status === 'Active'),
            inactive: by((i) => i.status === 'Inactive'),
            completed: by((i) => i.status === 'Completed'),
            pending: by((i) => i.verification_status === 'Pending'),
            certificates: by((i) => Boolean(i.certificate)),
            derived: true,
        };
    }, [summary.data, list]);

    const departments = useMemo(() => {
        const counts = new Map();

        list.forEach((intern) => {
            const name = intern.department?.trim();
            if (!name) return;
            counts.set(name, (counts.get(name) ?? 0) + 1);
        });

        return [...counts.entries()]
            .map(([name, count]) => ({ name, count }))
            .sort((a, b) => b.count - a.count)
            .slice(0, 6);
    }, [list]);

    const recent = useMemo(
        () =>
            [...list]
                .sort(
                    (a, b) =>
                        new Date(b.start_date ?? 0) - new Date(a.start_date ?? 0),
                )
                .slice(0, 6),
        [list],
    );

    // The summary already computes these; the dashboard only shapes them.
    const monthly = useMemo(() => {
        const series = summary.data?.monthly_intern_count ?? [];

        return series.map((point) => {
            const [year, month] = String(point.month).split('-');
            const date = new Date(Number(year), Number(month) - 1, 1);
            return {
                label: date.toLocaleDateString(undefined, {
                    month: 'long',
                    year: 'numeric',
                }),
                short: date.toLocaleDateString(undefined, { month: 'short' }),
                value: point.count,
            };
        });
    }, [summary.data]);

    const modes = useMemo(() => {
        const distribution = summary.data?.internship_mode_distribution ?? {};

        return Object.entries(distribution)
            .filter(([, count]) => count > 0)
            .sort((a, b) => b[1] - a[1])
            .map(([label, value]) => ({ label, value }));
    }, [summary.data]);

    const attendanceSplit = useMemo(() => {
        const split = summary.data?.attendance_distribution ?? {};
        return [
            { label: 'Present', value: split.present ?? 0 },
            { label: 'Absent', value: split.absent ?? 0 },
            { label: 'Leave', value: split.leave ?? 0 },
        ].filter((entry) => entry.value > 0);
    }, [summary.data]);

    const recentCertificates = summary.data?.latest_verifications ?? [];

    const maxDepartment = departments[0]?.count ?? 1;
    const loading = interns.loading || (isAdmin && summary.loading);

    return (
        <div className="page">
            <header className="page__header">
                <div>
                    <h1 className="page__title">
                        Welcome back{user?.full_name ? `, ${user.full_name.split(' ')[0]}` : ''}
                    </h1>
                    <p className="page__subtitle">
                        A live view of the internship programme and the credentials issued
                        against it.
                    </p>
                </div>

                <div className="page__actions">
                    <Button
                        variant="secondary"
                        icon="refresh"
                        onClick={() => {
                            interns.reload();
                            if (isAdmin) {
                                summary.reload();
                                onboardingStats.reload();
                            }
                        }}
                    >
                        Refresh
                    </Button>
                    <Button to="/dashboard/interns" variant="primary" icon="users">
                        Manage interns
                    </Button>
                </div>
            </header>

            {summary.error && summary.error.status === 403 && (
                <Alert variant="info">
                    Programme totals are limited to administrator accounts, so the figures
                    below are counted from the interns you can see.
                </Alert>
            )}

            {isAdmin && onboardingStats.data?.pending > 0 && (
                <div style={{ marginBottom: '1.25rem' }}>
                    <Alert variant="warning" icon="inbox">
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.75rem', width: '100%' }}>
                            <div>
                                <strong>{onboardingStats.data.pending} candidate{onboardingStats.data.pending > 1 ? 's' : ''} waiting in Onboarding Bin</strong>
                                <div style={{ fontSize: '0.85rem', marginTop: '0.2rem' }}>
                                    Applicants have submitted details via the open onboarding form and are awaiting role, domain & mentor assignment to enter the interns roster.
                                </div>
                            </div>
                            <Button
                                size="sm"
                                variant="primary"
                                iconRight="arrowRight"
                                onClick={() => navigate('/dashboard/interns?tab=onboarding')}
                            >
                                Review & Onboard
                            </Button>
                        </div>
                    </Alert>
                </div>
            )}

            {interns.error ? (
                <Card>
                    <CardBody>
                        <ErrorState error={interns.error} onRetry={interns.reload} />
                    </CardBody>
                </Card>
            ) : (
                <>
                    {/* ---------------- Metrics ---------------- */}
                    <div className="stat-grid">
                        <StatCard
                            label="Total interns"
                            value={loading ? '—' : formatNumber(stats?.total ?? 0)}
                            icon="users"
                            tint="brand"
                            loading={loading}
                            meta="All time"
                            action={
                                <button
                                    type="button"
                                    className="stat-card__link"
                                    onClick={() => navigate('/dashboard/interns')}
                                >
                                    View all
                                    <Icon name="arrowRight" size={13} />
                                </button>
                            }
                        />

                        <StatCard
                            label="Active"
                            value={loading ? '—' : formatNumber(stats?.active ?? 0)}
                            icon="userCheck"
                            tint="green"
                            loading={loading}
                            meta={
                                stats?.total
                                    ? `${Math.round((stats.active / stats.total) * 100)}% of total`
                                    : '—'
                            }
                            action={
                                <button
                                    type="button"
                                    className="stat-card__link"
                                    onClick={() =>
                                        navigate('/dashboard/interns?status=Active')
                                    }
                                >
                                    View
                                    <Icon name="arrowRight" size={13} />
                                </button>
                            }
                        />

                        <StatCard
                            label="Completed"
                            value={loading ? '—' : formatNumber(stats?.completed ?? 0)}
                            icon="checkCircle"
                            tint="brand"
                            loading={loading}
                            meta="Finished placements"
                            action={
                                <button
                                    type="button"
                                    className="stat-card__link"
                                    onClick={() =>
                                        navigate('/dashboard/interns?status=Completed')
                                    }
                                >
                                    View
                                    <Icon name="arrowRight" size={13} />
                                </button>
                            }
                        />

                        <StatCard
                            label="Awaiting verification"
                            value={loading ? '—' : formatNumber(stats?.pending ?? 0)}
                            icon="clock"
                            tint="amber"
                            loading={loading}
                            meta="Needs review"
                            action={
                                <button
                                    type="button"
                                    className="stat-card__link"
                                    onClick={() =>
                                        navigate('/dashboard/interns?verification=Pending')
                                    }
                                >
                                    Review
                                    <Icon name="arrowRight" size={13} />
                                </button>
                            }
                        />
                    </div>

                    {/* ---------------- Admin Action Center (Respond Required) ---------------- */}
                    <Card className="dash-decision-center">
                        <CardHeader
                            title="Admin Action Center · Required Responses"
                            subtitle="Review overdue tenures, distribute document collection forms, and process submitted credentials."
                            icon="alertCircle"
                            action={
                                <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
                                    {tenureOverInterns.length > 0 && (
                                        <Badge variant="danger" icon="alertTriangle">
                                            {tenureOverInterns.length} Overdue
                                        </Badge>
                                    )}
                                    {pendingCollectionInterns.length > 0 && (
                                        <Badge variant="amber" icon="link">
                                            {pendingCollectionInterns.length} Links Pending
                                        </Badge>
                                    )}
                                    {submittedInterns.length > 0 && (
                                        <Badge variant="info" icon="fileCheck">
                                            {submittedInterns.length} Issue Credentials
                                        </Badge>
                                    )}
                                    {verifyInterns.length > 0 && (
                                        <Badge variant="success" icon="shieldCheck">
                                            {verifyInterns.length} Ready to Verify
                                        </Badge>
                                    )}
                                </div>
                            }
                        />

                        {/* Sub-navigation tabs */}
                        <div className="dash-decision-tabs">
                            <button
                                type="button"
                                className={cn('dash-decision-tab', actionTab === 'tenure' && 'is-active')}
                                onClick={() => setActionTab('tenure')}
                            >
                                <Icon name="clock" size={15} />
                                <span>Tenure Ended — Respond</span>
                                <span className={cn('dash-decision-pill', tenureOverInterns.length > 0 ? 'dash-decision-pill--danger' : undefined)} style={tenureOverInterns.length === 0 ? { background: 'var(--bg-sunken)', color: 'var(--text-muted)' } : undefined}>
                                    {tenureOverInterns.length}
                                </span>
                            </button>

                            <button
                                type="button"
                                className={cn('dash-decision-tab', actionTab === 'collect' && 'is-active')}
                                onClick={() => setActionTab('collect')}
                            >
                                <Icon name="link" size={15} />
                                <span>Completed — Send Doc Link</span>
                                <span className={cn('dash-decision-pill', pendingCollectionInterns.length > 0 ? 'dash-decision-pill--amber' : undefined)} style={pendingCollectionInterns.length === 0 ? { background: 'var(--bg-sunken)', color: 'var(--text-muted)' } : undefined}>
                                    {pendingCollectionInterns.length}
                                </span>
                            </button>

                            <button
                                type="button"
                                className={cn('dash-decision-tab', actionTab === 'submitted' && 'is-active')}
                                onClick={() => setActionTab('submitted')}
                            >
                                <Icon name="fileCheck" size={15} />
                                <span>Completed & Docs Submitted</span>
                                <span className={cn('dash-decision-pill', submittedInterns.length > 0 ? 'dash-decision-pill--green' : undefined)} style={submittedInterns.length === 0 ? { background: 'var(--bg-sunken)', color: 'var(--text-muted)' } : undefined}>
                                    {submittedInterns.length}
                                </span>
                            </button>

                            <button
                                type="button"
                                className={cn('dash-decision-tab', actionTab === 'verify' && 'is-active')}
                                onClick={() => setActionTab('verify')}
                            >
                                <Icon name="shieldCheck" size={15} />
                                <span>Certificate Issued — Verify Record</span>
                                <span className={cn('dash-decision-pill', verifyInterns.length > 0 ? 'dash-decision-pill--green' : undefined)} style={verifyInterns.length === 0 ? { background: 'var(--bg-sunken)', color: 'var(--text-muted)' } : undefined}>
                                    {verifyInterns.length}
                                </span>
                            </button>
                        </div>

                        {/* Tab helper banner */}
                        <div className="dash-decision-desc">
                            {actionTab === 'tenure' && (
                                <span>
                                    <strong>Action Required:</strong> These interns have reached or passed their scheduled end date. Admin must respond: <strong>Extend</strong> duration, mark as <strong>Completed</strong>, or <strong>Terminate</strong>.
                                </span>
                            )}
                            {actionTab === 'collect' && (
                                <span>
                                    <strong>Action Required:</strong> These interns have completed their internship. Copy their unique submission link and send it to them to collect their Intern Photo, Internship Document, and Feedback.
                                </span>
                            )}
                            {actionTab === 'submitted' && (
                                <span>
                                    <strong>Action Required:</strong> These completed interns have submitted their documents. Issue their <strong>Certificate</strong> and <strong>LOR</strong>. If issuing both, candidates automatically advance to "Verify Record". If providing only completion certificate, click <strong>Cert Only · Move to Verify</strong>.
                                </span>
                            )}
                            {actionTab === 'verify' && (
                                <span>
                                    <strong>Action Required:</strong> Certificate has been issued for these interns. All issued credentials must be <strong>frozen & locked</strong> before record verification can be signed off.
                                </span>
                            )}
                        </div>


                        {/* Tab Content */}
                        {actionTab === 'tenure' && (
                            tenureOverInterns.length === 0 ? (
                                <CardBody>
                                    <EmptyState
                                        icon="checkCircle"
                                        title="No overdue intern tenures"
                                        message="All active interns are currently within their scheduled internship duration."
                                    />
                                </CardBody>
                            ) : (
                                <div className="table-scroll">
                                    <table className="table">
                                        <thead>
                                            <tr>
                                                <th scope="col">Intern</th>
                                                <th scope="col">Department & Role</th>
                                                <th scope="col">Tenure Duration</th>
                                                <th scope="col">Overdue Notice</th>
                                                <th scope="col" style={{ textAlign: 'right' }}>Admin Response</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {tenureOverInterns.map((intern) => (
                                                <tr key={intern.id}>
                                                    <td>
                                                        <div className="cell-person">
                                                            <Avatar name={intern.name} size="sm" />
                                                            <div>
                                                                <span
                                                                    className="table__primary is-clickable"
                                                                    onClick={() => navigate(`/dashboard/interns/${intern.id}`)}
                                                                >
                                                                    {orEmpty(intern.name)}
                                                                </span>
                                                                <small className="mono">
                                                                    {orEmpty(intern.intern_id || intern.email)}
                                                                </small>
                                                            </div>
                                                        </div>
                                                    </td>
                                                    <td>
                                                        <div>
                                                            <span>{orEmpty(intern.department)}</span>
                                                            <small style={{ display: 'block', color: 'var(--text-muted)' }}>
                                                                {orEmpty(intern.internship_role)}
                                                            </small>
                                                        </div>
                                                    </td>
                                                    <td>
                                                        <div style={{ fontSize: 'var(--text-xs)' }}>
                                                            <span>{formatDate(intern.start_date)} → <strong>{formatDate(intern.end_date)}</strong></span>
                                                            {intern.is_extended && (
                                                                <Badge variant="warning" style={{ display: 'inline-block', marginTop: '2px', fontSize: '10px' }}>
                                                                    Extended
                                                                </Badge>
                                                            )}
                                                        </div>
                                                    </td>
                                                    <td>
                                                        <Badge variant="danger" icon="alertTriangle">
                                                            {formatDaysOverdue(intern.end_date)}
                                                        </Badge>
                                                    </td>
                                                    <td>
                                                        <div className="dash-table-actions" style={{ justifyContent: 'flex-end' }}>
                                                            <Button
                                                                size="sm"
                                                                variant="secondary"
                                                                icon="calendar"
                                                                onClick={() => setExtendingIntern(intern)}
                                                            >
                                                                Extend
                                                            </Button>
                                                            <Button
                                                                size="sm"
                                                                variant="primary"
                                                                icon="checkCircle"
                                                                loading={completingId === intern.id}
                                                                onClick={() => handleMarkCompleted(intern)}
                                                            >
                                                                Mark Completed
                                                            </Button>
                                                            <Button
                                                                size="sm"
                                                                variant="danger"
                                                                icon="userX"
                                                                onClick={() => setTerminatingIntern(intern)}
                                                            >
                                                                Terminate
                                                            </Button>
                                                        </div>
                                                    </td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            )
                        )}

                        {actionTab === 'collect' && (
                            pendingCollectionInterns.length === 0 ? (
                                <CardBody>
                                    <EmptyState
                                        icon="fileCheck"
                                        title="No pending document collection links"
                                        message="All completed interns have already submitted their feedback and documents, or no placements are waiting for links."
                                    />
                                </CardBody>
                            ) : (
                                <div className="table-scroll">
                                    <table className="table">
                                        <thead>
                                            <tr>
                                                <th scope="col">Intern</th>
                                                <th scope="col">Department & Role</th>
                                                <th scope="col">Completed On</th>
                                                <th scope="col">Document Status</th>
                                                <th scope="col" style={{ textAlign: 'right' }}>Admin Response</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {pendingCollectionInterns.map((intern) => {
                                                const subUrl = `/submit-documents/${encodeURIComponent(intern.intern_id || intern.id)}`;
                                                return (
                                                    <tr key={intern.id}>
                                                        <td>
                                                            <div className="cell-person">
                                                                <Avatar name={intern.name} size="sm" />
                                                                <div>
                                                                    <span
                                                                        className="table__primary is-clickable"
                                                                        onClick={() => navigate(`/dashboard/interns/${intern.id}`)}
                                                                    >
                                                                        {orEmpty(intern.name)}
                                                                    </span>
                                                                    <small className="mono">
                                                                        {orEmpty(intern.intern_id || intern.email)}
                                                                    </small>
                                                                </div>
                                                            </div>
                                                        </td>
                                                        <td>
                                                            <div>
                                                                <span>{orEmpty(intern.department)}</span>
                                                                <small style={{ display: 'block', color: 'var(--text-muted)' }}>
                                                                    {orEmpty(intern.internship_role)}
                                                                </small>
                                                            </div>
                                                        </td>
                                                        <td>
                                                            <span>{formatDate(intern.end_date)}</span>
                                                        </td>
                                                        <td>
                                                            <Badge variant="amber" icon="clock">
                                                                Pending to receive
                                                            </Badge>
                                                        </td>
                                                        <td>
                                                            <div className="dash-table-actions" style={{ justifyContent: 'flex-end' }}>
                                                                <Button
                                                                    size="sm"
                                                                    variant="primary"
                                                                    icon="link"
                                                                    onClick={() => handleCopyLink(intern)}
                                                                >
                                                                    Copy Link
                                                                </Button>
                                                                <Button
                                                                    size="sm"
                                                                    variant="secondary"
                                                                    icon="externalLink"
                                                                    onClick={() => window.open(subUrl, '_blank')}
                                                                >
                                                                    Open Form
                                                                </Button>
                                                                <Button
                                                                    size="sm"
                                                                    variant="ghost"
                                                                    icon="user"
                                                                    onClick={() => navigate(`/dashboard/interns/${intern.id}`)}
                                                                >
                                                                    Profile
                                                                </Button>
                                                            </div>
                                                        </td>
                                                    </tr>
                                                );
                                            })}
                                        </tbody>
                                    </table>
                                </div>
                            )
                        )}

                        {actionTab === 'submitted' && (
                            submittedInterns.length === 0 ? (
                                <CardBody>
                                    <EmptyState
                                        icon="inbox"
                                        title="No submitted documents awaiting review"
                                        message="When completed interns submit their photo, internship document, and feedback, they will appear here."
                                    />
                                </CardBody>
                            ) : (
                                <div className="table-scroll">
                                    <table className="table">
                                        <thead>
                                            <tr>
                                                <th scope="col">Intern</th>
                                                <th scope="col">Feedback & Rating</th>
                                                <th scope="col">Submitted Documents</th>
                                                <th scope="col">Credentials</th>
                                                <th scope="col" style={{ textAlign: 'right' }}>Admin Response</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {submittedInterns.map((intern) => {
                                                const hasCert = Boolean(intern.has_certificate || intern.certificate);
                                                const hasLor = Boolean(intern.has_lor || intern.lor);
                                                return (
                                                    <tr key={intern.id}>
                                                        <td>
                                                            <div className="cell-person">
                                                                <Avatar name={intern.name} size="sm" />
                                                                <div>
                                                                    <span
                                                                        className="table__primary is-clickable"
                                                                        onClick={() => navigate(`/dashboard/interns/${intern.id}?tab=collection`)}
                                                                    >
                                                                        {orEmpty(intern.name)}
                                                                    </span>
                                                                    <small className="mono">
                                                                        {orEmpty(intern.intern_id || intern.email)}
                                                                    </small>
                                                                </div>
                                                            </div>
                                                        </td>
                                                        <td>
                                                            <div>
                                                                {intern.rating ? (
                                                                    <Badge variant="brand" style={{ fontWeight: 600 }}>
                                                                        ★ {intern.rating} / 5
                                                                    </Badge>
                                                                ) : (
                                                                    <Badge variant="neutral">Feedback Submitted</Badge>
                                                                )}
                                                                {intern.experience_feedback && (
                                                                    <small
                                                                        className="truncate"
                                                                        style={{ display: 'block', maxWidth: '200px', color: 'var(--text-muted)' }}
                                                                        title={intern.experience_feedback}
                                                                    >
                                                                        "{intern.experience_feedback}"
                                                                    </small>
                                                                )}
                                                            </div>
                                                        </td>
                                                        <td>
                                                            <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
                                                                <Badge variant="green" icon="check">Photo</Badge>
                                                                <Badge variant="green" icon="check">Internship Doc</Badge>
                                                            </div>
                                                        </td>
                                                        <td>
                                                            <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
                                                                {hasCert ? (
                                                                    <Badge variant="success" icon="award">{intern.certificate_number || 'Cert Issued'}</Badge>
                                                                ) : (
                                                                    <Badge variant="neutral">No Cert</Badge>
                                                                )}
                                                                {hasLor ? (
                                                                    <Badge variant="info" icon="scroll">{intern.lor_reference || 'LOR Issued'}</Badge>
                                                                ) : (
                                                                    <Badge variant="neutral">No LOR</Badge>
                                                                )}
                                                            </div>
                                                        </td>
                                                        <td>
                                                            <div className="dash-table-actions" style={{ justifyContent: 'flex-end' }}>
                                                                {!hasCert && (
                                                                    <Button
                                                                        size="sm"
                                                                        variant="primary"
                                                                        icon="award"
                                                                        onClick={() => setCertInternId(intern.id)}
                                                                    >
                                                                        Issue Certificate
                                                                    </Button>
                                                                )}
                                                                {hasCert && !hasLor && (
                                                                    <>
                                                                        <Button
                                                                            size="sm"
                                                                            variant="secondary"
                                                                            icon="scroll"
                                                                            onClick={() => setLorInternId(intern.id)}
                                                                        >
                                                                            Issue LOR
                                                                        </Button>
                                                                        <Button
                                                                            size="sm"
                                                                            variant="outline"
                                                                            icon="arrowRight"
                                                                            loading={skippingLorId === intern.id}
                                                                            onClick={() => handleSkipLor(intern)}
                                                                            title="Provide Completion Certificate only (Skip LOR) and advance to Verify Record tab"
                                                                        >
                                                                            Cert Only · Move to Verify
                                                                        </Button>
                                                                    </>
                                                                )}
                                                                <Button
                                                                    size="sm"
                                                                    variant="ghost"
                                                                    icon="eye"
                                                                    onClick={() => navigate(`/dashboard/interns/${intern.id}?tab=collection`)}
                                                                >
                                                                    Review
                                                                </Button>
                                                            </div>
                                                        </td>
                                                    </tr>
                                                );
                                            })}
                                        </tbody>
                                    </table>
                                </div>
                            )
                        )}

                        {/* 4. Certificate Issued Interns to Verify Record */}
                        {actionTab === 'verify' && (
                            verifyInterns.length === 0 ? (
                                <CardBody>
                                    <EmptyState
                                        icon="shieldCheck"
                                        title="No records pending verification"
                                        message="When certificates and LORs are issued, candidates will appear here for freeze check and final verification sign-off."
                                    />
                                </CardBody>
                            ) : (
                                <div className="table-scroll">
                                    <table className="table">
                                        <thead>
                                            <tr>
                                                <th scope="col">Intern</th>
                                                <th scope="col">Issued Credentials</th>
                                                <th scope="col">Freeze Status</th>
                                                <th scope="col">Verification Status</th>
                                                <th scope="col" style={{ textAlign: 'right' }}>Admin Response</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {verifyInterns.map((intern) => {
                                                const certFrozen = Boolean(intern.is_certificate_frozen);
                                                const lorFrozen = intern.has_lor ? Boolean(intern.is_lor_frozen) : true;
                                                const allFrozen = certFrozen && lorFrozen;

                                                return (
                                                    <tr key={intern.id}>
                                                        <td>
                                                            <div className="cell-person">
                                                                <Avatar name={intern.name} size="sm" />
                                                                <div>
                                                                    <span
                                                                        className="table__primary is-clickable"
                                                                        onClick={() => navigate(`/dashboard/interns/${intern.id}`)}
                                                                    >
                                                                        {orEmpty(intern.name)}
                                                                    </span>
                                                                    <small className="mono">
                                                                        {orEmpty(intern.intern_id || intern.email)}
                                                                    </small>
                                                                </div>
                                                            </div>
                                                        </td>
                                                        <td>
                                                            <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', alignItems: 'center' }}>
                                                                <Badge
                                                                    variant="success"
                                                                    icon="award"
                                                                    className="is-clickable"
                                                                    title="Open certificate detail page"
                                                                    onClick={() => {
                                                                        if (intern.certificate_id) {
                                                                            navigate(`/dashboard/certificates/${intern.certificate_id}`);
                                                                        }
                                                                    }}
                                                                >
                                                                    {intern.certificate_number || 'Certificate Issued'}
                                                                </Badge>

                                                                {intern.has_lor && (
                                                                    <Badge
                                                                        variant="info"
                                                                        icon="scroll"
                                                                        className="is-clickable"
                                                                        title="View and freeze LOR"
                                                                        onClick={() => setViewingLorIntern(intern)}
                                                                    >
                                                                        {intern.lor_reference || 'LOR Issued'}
                                                                    </Badge>
                                                                )}

                                                                {intern.lor_skipped && !intern.has_lor && (
                                                                    <Badge variant="neutral" icon="check">
                                                                        Cert Only (No LOR)
                                                                    </Badge>
                                                                )}
                                                            </div>
                                                        </td>
                                                        <td>
                                                            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
                                                                {allFrozen ? (
                                                                    <Badge variant="success" icon="lock">
                                                                        Frozen & Locked
                                                                    </Badge>
                                                                ) : (
                                                                    <>
                                                                        {!certFrozen && (
                                                                            <Badge variant="danger" icon="alertTriangle">
                                                                                Cert Unfrozen
                                                                            </Badge>
                                                                        )}
                                                                        {intern.has_lor && !lorFrozen && (
                                                                            <Badge variant="warning" icon="alertTriangle">
                                                                                LOR Unfrozen
                                                                            </Badge>
                                                                        )}
                                                                    </>
                                                                )}
                                                            </div>
                                                        </td>
                                                        <td>
                                                            <Badge
                                                                variant={allFrozen ? 'green' : 'amber'}
                                                                icon={allFrozen ? 'checkCircle' : 'clock'}
                                                            >
                                                                {allFrozen ? 'Ready to Verify' : 'Freeze Required'}
                                                            </Badge>
                                                        </td>
                                                        <td>
                                                            <div className="dash-table-actions" style={{ justifyContent: 'flex-end' }}>
                                                                {!certFrozen && (
                                                                    <Button
                                                                        size="sm"
                                                                        variant="secondary"
                                                                        icon="eye"
                                                                        onClick={() => {
                                                                            if (intern.certificate_id) {
                                                                                navigate(`/dashboard/certificates/${intern.certificate_id}`);
                                                                            } else {
                                                                                navigate(`/dashboard/certificates`);
                                                                            }
                                                                        }}
                                                                        title="Open certificate to freeze it"
                                                                    >
                                                                        Freeze Cert
                                                                    </Button>
                                                                )}

                                                                {intern.has_lor && !lorFrozen && (
                                                                    <Button
                                                                        size="sm"
                                                                        variant="secondary"
                                                                        icon="scroll"
                                                                        onClick={() => setViewingLorIntern(intern)}
                                                                        title="Open LOR to freeze it"
                                                                    >
                                                                        Freeze LOR
                                                                    </Button>
                                                                )}

                                                                {intern.lor_skipped && !intern.has_lor && (
                                                                    <Button
                                                                        size="sm"
                                                                        variant="ghost"
                                                                        icon="undo"
                                                                        loading={skippingLorId === intern.id}
                                                                        onClick={() => handleUnskipLor(intern)}
                                                                        title="Restore LOR requirement and return candidate to Issue Credentials tab"
                                                                    >
                                                                        Require LOR
                                                                    </Button>
                                                                )}

                                                                <Button
                                                                    size="sm"
                                                                    variant={allFrozen ? 'primary' : 'outline'}
                                                                    icon="shieldCheck"
                                                                    onClick={() => handleStartVerify(intern)}
                                                                >
                                                                    Verify Record
                                                                </Button>
                                                            </div>
                                                        </td>
                                                    </tr>
                                                );
                                            })}
                                        </tbody>
                                    </table>
                                </div>
                            )
                        )}

                    </Card>

                    {/* ---------------- Charts ---------------- */}
                    <div className="dash-charts">
                        <Card>
                            <CardHeader
                                title="Interns joining by month"
                                icon="trendingUp"
                                subtitle={
                                    monthly.length
                                        ? `${monthly.length} month${monthly.length === 1 ? '' : 's'} with intake`
                                        : undefined
                                }
                            />
                            <CardBody>
                                {loading ? (
                                    <Skeleton height="200px" />
                                ) : (
                                    <LineChart
                                        data={monthly}
                                        label="Interns joining by month"
                                        valueSuffix=" interns"
                                    />
                                )}
                            </CardBody>
                        </Card>

                        <Card>
                            <CardHeader title="Internship mode" icon="pieChart" />
                            <CardBody>
                                {loading ? (
                                    <Skeleton height="200px" />
                                ) : (
                                    <DonutChart
                                        data={modes}
                                        centreLabel="interns"
                                    />
                                )}
                            </CardBody>
                        </Card>
                    </div>

                    <div className="dash-columns">
                        {/* ---------------- Departments ---------------- */}
                        <Card>
                            <CardHeader
                                title="Interns by department"
                                icon="barChart"
                                subtitle={
                                    departments.length > 0
                                        ? `Top ${departments.length} of ${new Set(list.map((i) => i.department).filter(Boolean)).size}`
                                        : undefined
                                }
                            />

                            <CardBody>
                                {loading ? (
                                    <div className="dash-bars">
                                        {[0, 1, 2, 3].map((row) => (
                                            <Skeleton key={row} height="34px" />
                                        ))}
                                    </div>
                                ) : departments.length === 0 ? (
                                    <EmptyState
                                        icon="barChart"
                                        title="No department data"
                                        message="Departments appear here once intern records include one."
                                    />
                                ) : (
                                    <div className="dash-bars">
                                        {departments.map((dept) => (
                                            <div className="dash-bar" key={dept.name}>
                                                <span
                                                    className="dash-bar__name truncate"
                                                    title={dept.name}
                                                >
                                                    {dept.name}
                                                </span>

                                                <Progress
                                                    value={dept.count}
                                                    max={maxDepartment}
                                                    label={`${dept.name}: ${dept.count} interns`}
                                                />

                                                <strong className="dash-bar__count">
                                                    {dept.count}
                                                </strong>
                                            </div>
                                        ))}
                                    </div>
                                )}
                            </CardBody>
                        </Card>

                        {/* ---------------- Quick actions ---------------- */}
                        <Card>
                            <CardHeader title="Quick actions" icon="zap" />

                            <CardBody>
                                <div className="dash-actions">
                                    <button
                                        type="button"
                                        className="dash-action"
                                        onClick={() => navigate('/dashboard/interns?new=1')}
                                    >
                                        <span className="dash-action__icon tint-brand">
                                            <Icon name="plus" size={18} />
                                        </span>
                                        <span>
                                            <strong>Add intern</strong>
                                            <small>Create a new record</small>
                                        </span>
                                    </button>

                                    <button
                                        type="button"
                                        className="dash-action"
                                        onClick={() => navigate('/dashboard/certificates')}
                                    >
                                        <span className="dash-action__icon tint-brand">
                                            <Icon name="award" size={18} />
                                        </span>
                                        <span>
                                            <strong>Certificates</strong>
                                            <small>Issue and review</small>
                                        </span>
                                    </button>

                                    <button
                                        type="button"
                                        className="dash-action"
                                        onClick={() => navigate('/dashboard/lor')}
                                    >
                                        <span className="dash-action__icon tint-brand">
                                            <Icon name="scroll" size={18} />
                                        </span>
                                        <span>
                                            <strong>Letters of rec.</strong>
                                            <small>Manage LORs</small>
                                        </span>
                                    </button>

                                    <button
                                        type="button"
                                        className="dash-action"
                                        onClick={() => navigate('/dashboard/attendance')}
                                    >
                                        <span className="dash-action__icon tint-brand">
                                            <Icon name="clipboard" size={18} />
                                        </span>
                                        <span>
                                            <strong>Attendance</strong>
                                            <small>Review percentages</small>
                                        </span>
                                    </button>
                                </div>

                                <div className="dash-issued">
                                    <div>
                                        <span className="stat-card__label">
                                            Certificates issued
                                        </span>
                                        <strong className="stat-card__value">
                                            {loading
                                                ? '—'
                                                : formatNumber(stats?.certificates ?? 0)}
                                        </strong>
                                    </div>
                                    <Badge variant="brand" icon="award">
                                        {stats?.total
                                            ? `${Math.round(((stats.certificates ?? 0) / stats.total) * 100)}% of interns`
                                            : 'No data'}
                                    </Badge>
                                </div>
                            </CardBody>
                        </Card>
                    </div>

                    <div className="dash-charts">
                        <Card>
                            <CardHeader
                                title="Attendance across the programme"
                                icon="pieChart"
                                subtitle="Recorded days, all interns"
                            />
                            <CardBody>
                                {loading ? (
                                    <Skeleton height="200px" />
                                ) : (
                                    <DonutChart
                                        data={attendanceSplit}
                                        centreLabel="days"
                                    />
                                )}
                            </CardBody>
                        </Card>

                        <Card>
                            <CardHeader
                                title="Recently issued certificates"
                                icon="award"
                                action={
                                    <Button
                                        to="/dashboard/certificates"
                                        variant="ghost"
                                        size="sm"
                                        iconRight="arrowRight"
                                    >
                                        View all
                                    </Button>
                                }
                            />
                            <CardBody>
                                {loading ? (
                                    <Skeleton height="160px" />
                                ) : recentCertificates.length === 0 ? (
                                    <EmptyState
                                        icon="award"
                                        title="Nothing issued yet"
                                        message="Certificates appear here as they are issued."
                                    />
                                ) : (
                                    <div className="dash-certs">
                                        {recentCertificates.map((cert) => (
                                            <div
                                                className="dash-cert"
                                                key={cert.certificate_number}
                                            >
                                                <span className="dash-cert__icon tint-brand">
                                                    <Icon name="award" size={16} />
                                                </span>
                                                <span className="dash-cert__text">
                                                    <strong>
                                                        {orEmpty(cert.intern_name)}
                                                    </strong>
                                                    <small className="mono">
                                                        {cert.certificate_number}
                                                    </small>
                                                </span>
                                                <span className="dash-cert__date">
                                                    {formatDate(cert.issue_date)}
                                                </span>
                                            </div>
                                        ))}
                                    </div>
                                )}
                            </CardBody>
                        </Card>
                    </div>

                    {/* ---------------- Recent interns ---------------- */}
                    <Card>
                        <CardHeader
                            title="Recently started"
                            icon="clock"
                            action={
                                <Button
                                    to="/dashboard/interns"
                                    variant="ghost"
                                    size="sm"
                                    iconRight="arrowRight"
                                >
                                    View all
                                </Button>
                            }
                        />

                        {loading ? (
                            <CardBody>
                                <div className="dash-bars">
                                    {[0, 1, 2].map((row) => (
                                        <Skeleton key={row} height="44px" />
                                    ))}
                                </div>
                            </CardBody>
                        ) : recent.length === 0 ? (
                            <CardBody>
                                <EmptyState
                                    icon="users"
                                    title="No interns yet"
                                    message="Once intern records exist they will appear here, most recent first."
                                    action={
                                        <Button
                                            to="/dashboard/interns?new=1"
                                            variant="primary"
                                            icon="plus"
                                        >
                                            Add the first intern
                                        </Button>
                                    }
                                />
                            </CardBody>
                        ) : (
                            <div className="table-scroll">
                                <table className="table">
                                    <thead>
                                        <tr>
                                            <th scope="col">Intern</th>
                                            <th scope="col">Department</th>
                                            <th scope="col">Role</th>
                                            <th scope="col">Started</th>
                                            <th scope="col">Status</th>
                                        </tr>
                                    </thead>

                                    <tbody>
                                        {recent.map((intern) => (
                                            <tr
                                                key={intern.id}
                                                className="is-clickable"
                                                onClick={() =>
                                                    navigate(`/dashboard/interns/${intern.id}`)
                                                }
                                            >
                                                <td>
                                                    <div className="cell-person">
                                                        <Avatar
                                                            name={intern.name}
                                                            size="sm"
                                                        />
                                                        <div>
                                                            <span className="table__primary">
                                                                {orEmpty(intern.name)}
                                                            </span>
                                                            <small>
                                                                {orEmpty(intern.email)}
                                                            </small>
                                                        </div>
                                                    </div>
                                                </td>
                                                <td>{orEmpty(intern.department)}</td>
                                                <td>{orEmpty(intern.internship_role)}</td>
                                                <td>{formatDate(intern.start_date)}</td>
                                                <td>
                                                    <StatusBadge status={intern.status} />
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        )}
                    </Card>
                </>
            )}

            {/* ---------------- Admin Response Modals ---------------- */}
            {extendingIntern && (
                <ExtendInternModal
                    intern={extendingIntern}
                    onClose={() => setExtendingIntern(null)}
                    onExtended={() => {
                        setExtendingIntern(null);
                        interns.reload();
                        if (isAdmin) summary.reload();
                    }}
                />
            )}

            {terminatingIntern && (
                <Modal
                    open
                    onClose={() => setTerminatingIntern(null)}
                    title="Confirm Internship Termination"
                    size="sm"
                    footer={
                        <>
                            <Button
                                variant="ghost"
                                onClick={() => setTerminatingIntern(null)}
                                disabled={terminatingLoading}
                            >
                                Cancel
                            </Button>
                            <Button
                                variant="danger"
                                icon="userX"
                                loading={terminatingLoading}
                                onClick={handleConfirmTerminate}
                            >
                                Terminate Internship
                            </Button>
                        </>
                    }
                >
                    <p style={{ margin: 0, color: 'var(--text-secondary)' }}>
                        Are you sure you want to terminate{' '}
                        <strong>{terminatingIntern.name}</strong> ({terminatingIntern.intern_id || `#${terminatingIntern.id}`})?
                        This will mark their status as <strong>Terminated</strong> and prevent certificate generation.
                    </p>
                </Modal>
            )}

            {certInternId && (
                <CertificateFormModal
                    initialInternId={certInternId}
                    onClose={() => setCertInternId(null)}
                    onSaved={() => {
                        setCertInternId(null);
                        interns.reload();
                        if (isAdmin) summary.reload();
                    }}
                />
            )}

            {lorInternId && (
                <LorFormModal
                    initialInternId={lorInternId}
                    onClose={() => setLorInternId(null)}
                    onSaved={() => {
                        setLorInternId(null);
                        interns.reload();
                        if (isAdmin) summary.reload();
                    }}
                />
            )}

            {verifyingIntern && (
                <VerifyInternModal
                    intern={verifyingIntern}
                    onClose={() => setVerifyingIntern(null)}
                    onVerified={() => {
                        setVerifyingIntern(null);
                        interns.reload();
                        if (isAdmin) summary.reload();
                    }}
                />
            )}

            {viewingLorIntern && (
                <LorViewerModal
                    internId={viewingLorIntern.id}
                    internName={viewingLorIntern.name}
                    onClose={() => setViewingLorIntern(null)}
                    onUpdated={() => {
                        interns.reload();
                        if (isAdmin) summary.reload();
                    }}
                />
            )}
        </div>
    );
}

