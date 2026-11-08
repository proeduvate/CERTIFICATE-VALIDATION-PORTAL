import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import Button, { IconButton } from '../../components/ui/Button';
import { Input, Select } from '../../components/ui/Field';
import Modal from '../../components/ui/Modal';
import {
    Avatar,
    Badge,
    Card,
    EmptyState,
    ErrorState,
    LoadingBlock,
    StatCard,
    StatusBadge,
} from '../../components/ui/Display';
import { Pagination, SortHeader } from '../../components/ui/Navigation';
import { useToast } from '../../components/ui/Toast';
import InternFormModal from './InternFormModal';
import ExtendInternModal from './ExtendInternModal';
import LorViewerModal from '../Lors/LorViewerModal';
import Icon from '../../components/ui/Icon';
import { useAsync } from '../../hooks/useAsync';

import useDebounce from '../../hooks/useDebounce';
import { useAuth } from '../../context/AuthContext';
import {
    completeIntern,
    deleteIntern,
    exportInterns,
    listInterns,
    reopenIntern,
    terminateIntern,
} from '../../services/interns';
import {
    listOnboardingSubmissions,
    getOnboardingStats,
    rejectOnboardingSubmission,
    deleteOnboardingSubmission,
} from '../../services/onboarding';
import cn from '../../lib/cn';
import { PAGE_SIZES, VERIFICATION_STATUS } from '../../config';
import { formatDate, formatNumber, orEmpty } from '../../lib/format';
import './interns.css';

/**
 * Intern directory.
 *
 * Rewritten from the mock version: the four summary tiles counted 248/178/70/96
 * against a table holding eight rows, the "Internship Mode" and "Duration"
 * selects had no state at all, and the pagination footer rendered pages 1–31
 * with no click handlers over a list that never paginated. Everything here is
 * derived from the records actually loaded.
 */
export default function Interns() {
    const navigate = useNavigate();
    const toast = useToast();
    const { isAdmin } = useAuth();
    const [searchParams, setSearchParams] = useSearchParams();

    const { data, error, loading, reload } = useAsync(
        (signal) => listInterns({ signal }),
        [],
    );

    // View switcher tab: directory or onboarding bin
    const mainTab = searchParams.get('tab') === 'onboarding' ? 'onboarding' : 'directory';
    const onboardingStatusFilter = searchParams.get('onboardingStatus') ?? 'pending';

    const [onboardingCandidate, setOnboardingCandidate] = useState(null);
    const [onboardingSearch, setOnboardingSearch] = useState('');
    const debouncedOnboardingSearch = useDebounce(onboardingSearch, 250);
    const [onboardingList, setOnboardingList] = useState([]);
    const [onboardingStats, setOnboardingStats] = useState({ pending: 0, onboarded: 0, rejected: 0, total: 0 });
    const [loadingOnboarding, setLoadingOnboarding] = useState(false);
    const [confirmRejectCandidate, setConfirmRejectCandidate] = useState(null);
    const [rejectingCandidate, setRejectingCandidate] = useState(false);
    const [confirmDeleteCandidate, setConfirmDeleteCandidate] = useState(null);
    const [deletingCandidate, setDeletingCandidate] = useState(false);

    // Filters live in the URL so a filtered view can be shared and survives
    // a refresh — the topbar search and dashboard tiles both link into it.
    const search = searchParams.get('q') ?? '';
    // Completed interns are kept out of the working list by default —
    // they are history, and mixing them in makes the active cohort hard to
    // read. The segmented control below switches view.
    const status = searchParams.get('status') ?? 'Active';
    const department = searchParams.get('department') ?? 'All';
    const mode = searchParams.get('mode') ?? 'All';
    const verification = searchParams.get('verification') ?? 'All';
    const page = Number(searchParams.get('page') ?? 1);
    const pageSize = Number(searchParams.get('size') ?? 10);

    const [searchInput, setSearchInput] = useState(search);
    const debouncedSearch = useDebounce(searchInput, 250);

    const [sort, setSort] = useState({ column: 'name', direction: 'asc' });
    const [editing, setEditing] = useState(null);
    const [confirmDelete, setConfirmDelete] = useState(null);
    const [deleting, setDeleting] = useState(false);
    const [exporting, setExporting] = useState(false);
    const [changingStatus, setChangingStatus] = useState(null);
    const [extending, setExtending] = useState(null);
    const [viewingLor, setViewingLor] = useState(null);

    const showForm = searchParams.get('new') === '1' || editing !== null || onboardingCandidate !== null;

    // Keep the input in step when the URL changes from elsewhere (the topbar
    // search, a dashboard tile). React's "adjust state on change" pattern,
    // which avoids an extra render pass compared with an effect.
    const [lastSearch, setLastSearch] = useState(search);
    if (search !== lastSearch) {
        setLastSearch(search);
        setSearchInput(search);
    }

    // Push the debounced term back into the URL.
    useEffect(() => {
        if (debouncedSearch === search) return;

        setSearchParams(
            (params) => {
                const next = new URLSearchParams(params);
                if (debouncedSearch) next.set('q', debouncedSearch);
                else next.delete('q');
                next.delete('page');
                return next;
            },
            { replace: true },
        );
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [debouncedSearch]);

    const setFilter = (key, value) => {
        setSearchParams((params) => {
            const next = new URLSearchParams(params);

            // Status defaults to Active, so "All" is a real choice that has to
            // be written rather than an absent parameter.
            const isDefault = key === 'status' ? value === 'Active' : value === 'All';

            if (value && !isDefault) next.set(key, value);
            else next.delete(key);

            next.delete('page');
            return next;
        });
    };

    const setPage = (value) => {
        setSearchParams((params) => {
            const next = new URLSearchParams(params);
            next.set('page', String(value));
            return next;
        });
    };

    const records = useMemo(() => (Array.isArray(data) ? data : []), [data]);

    const departments = useMemo(
        () =>
            [...new Set(records.map((r) => r.department).filter(Boolean))].sort((a, b) =>
                a.localeCompare(b),
            ),
        [records],
    );

    const modes = useMemo(
        () => [...new Set(records.map((r) => r.mode).filter(Boolean))].sort(),
        [records],
    );

    const filtered = useMemo(() => {
        const term = search.trim().toLowerCase();

        return records.filter((intern) => {
            if (status === 'Extended') {
                if (!intern.is_extended) return false;
            } else if (status !== 'All' && intern.status !== status) {
                return false;
            }
            if (department !== 'All' && intern.department !== department) return false;
            if (mode !== 'All' && intern.mode !== mode) return false;
            if (
                verification !== 'All' &&
                intern.verification_status !== verification
            )
                return false;

            if (!term) return true;

            return [
                intern.name,
                intern.email,
                intern.intern_id,
                intern.college,
                intern.department,
                intern.internship_role,
                intern.mentor,
            ]
                .filter(Boolean)
                .some((field) => String(field).toLowerCase().includes(term));
        });
    }, [records, search, status, department, mode, verification]);

    const sorted = useMemo(() => {
        const factor = sort.direction === 'asc' ? 1 : -1;

        return [...filtered].sort((a, b) => {
            const left = a[sort.column];
            const right = b[sort.column];

            if (left == null) return 1;
            if (right == null) return -1;

            if (sort.column === 'start_date' || sort.column === 'end_date') {
                return (new Date(left) - new Date(right)) * factor;
            }

            if (typeof left === 'number' && typeof right === 'number') {
                return (left - right) * factor;
            }

            return String(left).localeCompare(String(right)) * factor;
        });
    }, [filtered, sort]);

    const paged = useMemo(
        () => sorted.slice((page - 1) * pageSize, page * pageSize),
        [sorted, page, pageSize],
    );

    const stats = useMemo(
        () => ({
            total: records.length,
            active: records.filter((r) => r.status === 'Active').length,
            extended: records.filter((r) => r.is_extended).length,
            completed: records.filter((r) => r.status === 'Completed').length,
            terminated: records.filter((r) => r.status === 'Terminated').length,
            pending: records.filter((r) => r.verification_status === 'Pending').length,
        }),
        [records],
    );

    const activeFilters =
        (status !== 'Active') +
        (department !== 'All') +
        (mode !== 'All') +
        (verification !== 'All') +
        (search ? 1 : 0);

    const closeForm = () => {
        setEditing(null);
        setSearchParams((params) => {
            const next = new URLSearchParams(params);
            next.delete('new');
            return next;
        });
    };

    const handleExport = async () => {
        setExporting(true);
        try {
            await exportInterns();
            toast.success('Export ready', 'interns.xlsx has been downloaded.');
        } catch (err) {
            toast.error('Export failed', err?.message);
        } finally {
            setExporting(false);
        }
    };

    const toggleCompleted = async (intern) => {
        const isFinished = intern.status === 'Completed' || intern.status === 'Terminated';
        setChangingStatus(intern.id);

        try {
            if (isFinished) {
                await reopenIntern(intern.id);
                toast.success(`${intern.name} moved back to active`);
            } else {
                await completeIntern(intern.id);
                toast.success(
                    `${intern.name} marked completed`,
                    'They no longer appear in the active list.',
                );
            }
            reload();
        } catch (err) {
            toast.error('Could not update status', err?.message);
        } finally {
            setChangingStatus(null);
        }
    };

    const handleTerminate = async (intern) => {
        setChangingStatus(intern.id);
        try {
            await terminateIntern(intern.id);
            toast.success(
                `${intern.name} marked terminated`,
                'Their status is now Terminated.',
            );
            reload();
        } catch (err) {
            toast.error('Could not terminate intern', err?.message);
        } finally {
            setChangingStatus(null);
        }
    };

    const handleDelete = async () => {
        setDeleting(true);
        try {
            await deleteIntern(confirmDelete.id);
            toast.success('Intern deleted', `${confirmDelete.name} has been removed.`);
            setConfirmDelete(null);
            reload();
        } catch (err) {
            toast.error('Could not delete', err?.message);
        } finally {
            setDeleting(false);
        }
    };

    const loadOnboardingData = async () => {
        setLoadingOnboarding(true);
        try {
            const [subs, st] = await Promise.all([
                listOnboardingSubmissions({
                    status: onboardingStatusFilter,
                    q: debouncedOnboardingSearch || undefined,
                }),
                getOnboardingStats(),
            ]);
            setOnboardingList(subs);
            setOnboardingStats(st);
        } catch (err) {
            console.error('Failed to load onboarding submissions', err);
        } finally {
            setLoadingOnboarding(false);
        }
    };

    useEffect(() => {
        getOnboardingStats().then(setOnboardingStats).catch(() => {});
    }, []);

    useEffect(() => {
        if (mainTab === 'onboarding') {
            loadOnboardingData();
        }
    }, [mainTab, onboardingStatusFilter, debouncedOnboardingSearch]);

    const handleCopyFormLink = () => {
        const url = `${window.location.origin}/onboard`;
        navigator.clipboard.writeText(url);
        toast.success(
            'Form link copied!',
            'Public onboarding form link copied to clipboard. Share with candidates.',
        );
    };

    const handleRejectCandidate = async () => {
        if (!confirmRejectCandidate) return;
        setRejectingCandidate(true);
        try {
            await rejectOnboardingSubmission(confirmRejectCandidate.id);
            toast.success(
                'Candidate rejected',
                `${confirmRejectCandidate.name} marked as rejected.`,
            );
            setConfirmRejectCandidate(null);
            loadOnboardingData();
        } catch (err) {
            toast.error('Rejection failed', err?.message);
        } finally {
            setRejectingCandidate(false);
        }
    };

    const handleDeleteCandidateSubmission = async () => {
        if (!confirmDeleteCandidate) return;
        setDeletingCandidate(true);
        try {
            await deleteOnboardingSubmission(confirmDeleteCandidate.id);
            toast.success(
                'Submission deleted',
                `Application for ${confirmDeleteCandidate.name} was removed.`,
            );
            setConfirmDeleteCandidate(null);
            loadOnboardingData();
        } catch (err) {
            toast.error('Deletion failed', err?.message);
        } finally {
            setDeletingCandidate(false);
        }
    };

    const handleFormModalSaved = () => {
        if (onboardingCandidate) {
            setOnboardingCandidate(null);
            loadOnboardingData();
            reload();
        } else {
            closeForm();
            reload();
        }
    };

    const handleFormModalClose = () => {
        if (onboardingCandidate) {
            setOnboardingCandidate(null);
        } else {
            closeForm();
        }
    };

    return (
        <div className="page">
            <header className="page__header">
                <div>
                    <h1 className="page__title">Interns</h1>
                    <p className="page__subtitle">
                        {mainTab === 'onboarding'
                            ? `Onboarding Bin: ${onboardingStats.pending} candidate${onboardingStats.pending === 1 ? '' : 's'} waiting for roster activation`
                            : loading
                              ? 'Loading records…'
                              : `${formatNumber(filtered.length)} of ${formatNumber(records.length)} records`}
                    </p>
                </div>

                <div className="page__actions">
                    <Button
                        variant="secondary"
                        icon="link"
                        onClick={handleCopyFormLink}
                        title="Copy public onboarding form link to clipboard"
                    >
                        Share Form Link
                    </Button>

                    {mainTab === 'directory' && (
                        <Button
                            variant="secondary"
                            icon="spreadsheet"
                            onClick={handleExport}
                            loading={exporting}
                        >
                            Export
                        </Button>
                    )}

                    {isAdmin && (
                        <Button
                            variant="primary"
                            icon="plus"
                            onClick={() => setSearchParams({ new: '1' })}
                        >
                            Add intern
                        </Button>
                    )}
                </div>
            </header>

            {/* ---------------- Main View Switcher ---------------- */}
            <div className="interns-nav">
                <button
                    type="button"
                    className={cn('interns-nav__tab', mainTab === 'directory' && 'interns-nav__tab--active')}
                    onClick={() => {
                        setSearchParams((params) => {
                            const next = new URLSearchParams(params);
                            next.delete('tab');
                            return next;
                        });
                    }}
                >
                    <Icon name="users" size={16} />
                    <span>Interns Directory</span>
                    <span className="interns-nav__badge">{formatNumber(records.length)}</span>
                </button>

                <button
                    type="button"
                    className={cn('interns-nav__tab', mainTab === 'onboarding' && 'interns-nav__tab--active')}
                    onClick={() => {
                        setSearchParams((params) => {
                            const next = new URLSearchParams(params);
                            next.set('tab', 'onboarding');
                            return next;
                        });
                    }}
                >
                    <Icon name="inbox" size={16} />
                    <span>Onboarding Bin (Waiting for Onboard)</span>
                    {onboardingStats?.pending > 0 && (
                        <span className="interns-nav__badge interns-nav__badge--amber">
                            {onboardingStats.pending} waiting
                        </span>
                    )}
                </button>
            </div>

            {mainTab === 'onboarding' ? (
                <>
                    {/* ---------------- Onboarding Bin Metrics ---------------- */}
                    <div className="stat-grid">
                        <StatCard
                            label="Waiting for Onboard"
                            value={formatNumber(onboardingStats.pending)}
                            icon="clock"
                            tint="amber"
                            loading={loadingOnboarding}
                            meta="Pending admin review"
                        />
                        <StatCard
                            label="Total Received"
                            value={formatNumber(onboardingStats.total)}
                            icon="inbox"
                            tint="brand"
                            loading={loadingOnboarding}
                            meta="All applications"
                        />
                        <StatCard
                            label="Onboarded to Roster"
                            value={formatNumber(onboardingStats.onboarded)}
                            icon="userCheck"
                            tint="green"
                            loading={loadingOnboarding}
                            meta="Activated interns"
                        />
                        <StatCard
                            label="Rejected"
                            value={formatNumber(onboardingStats.rejected)}
                            icon="userX"
                            tint="neutral"
                            loading={loadingOnboarding}
                            meta="Archived applications"
                        />
                    </div>

                    {/* ---------------- Onboarding Bin Toolbar ---------------- */}
                    <div className="toolbar">
                        <Input
                            icon="search"
                            type="search"
                            placeholder="Search candidate name, email, college, department, location…"
                            value={onboardingSearch}
                            onChange={(e) => setOnboardingSearch(e.target.value)}
                            fieldClassName="toolbar__search"
                            aria-label="Search candidates in bin"
                        />

                        <div className="toolbar__filters">
                            <Select
                                value={onboardingStatusFilter}
                                onChange={(e) => {
                                    const nextStatus = e.target.value;
                                    setSearchParams((params) => {
                                        const next = new URLSearchParams(params);
                                        if (nextStatus === 'pending') next.delete('onboardingStatus');
                                        else next.set('onboardingStatus', nextStatus);
                                        return next;
                                    });
                                }}
                                aria-label="Filter by onboarding status"
                                options={[
                                    { value: 'pending', label: `Waiting for Onboard (${onboardingStats.pending})` },
                                    { value: 'onboarded', label: `Onboarded (${onboardingStats.onboarded})` },
                                    { value: 'rejected', label: `Rejected (${onboardingStats.rejected})` },
                                    { value: 'all', label: `All Applications (${onboardingStats.total})` },
                                ]}
                            />

                            <Button
                                variant="secondary"
                                icon="link"
                                onClick={handleCopyFormLink}
                            >
                                Copy Form Link
                            </Button>
                        </div>
                    </div>

                    {/* ---------------- Onboarding Bin Table ---------------- */}
                    <Card>
                        {loadingOnboarding ? (
                            <LoadingBlock label="Loading onboarding submissions…" />
                        ) : onboardingList.length === 0 ? (
                            <EmptyState
                                icon="inbox"
                                title={
                                    onboardingStatusFilter === 'pending'
                                        ? 'No candidates waiting for onboarding'
                                        : 'No submissions found'
                                }
                                message={
                                    onboardingStatusFilter === 'pending'
                                        ? 'When prospective interns submit the open onboarding form, their applications appear here in the admin bin awaiting role and mentor assignment.'
                                        : 'No candidate records match your current filter.'
                                }
                                action={
                                    <Button variant="secondary" icon="link" onClick={handleCopyFormLink}>
                                        Copy Onboarding Form Link
                                    </Button>
                                }
                            />
                        ) : (
                            <div className="table-scroll">
                                <table className="table">
                                    <thead>
                                        <tr>
                                            <th>Candidate</th>
                                            <th>Academics</th>
                                            <th>Location</th>
                                            <th>Profiles</th>
                                            <th>Submitted</th>
                                            <th>Status</th>
                                            <th style={{ textAlign: 'right' }}>Actions</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {onboardingList.map((item) => (
                                            <tr key={item.id}>
                                                <td>
                                                    <div className="onboarding-candidate-cell">
                                                        <Avatar name={item.name} size="md" />
                                                        <div className="onboarding-candidate-cell__info">
                                                            <div className="onboarding-candidate-cell__name">{item.name}</div>
                                                            <div className="onboarding-candidate-cell__sub">
                                                                <a href={`mailto:${item.email}`} style={{ color: 'inherit' }}>{item.email}</a>
                                                                <span>•</span>
                                                                <a href={`tel:${item.mobile}`} style={{ color: 'inherit' }}>{item.mobile}</a>
                                                            </div>
                                                            {item.dob && (
                                                                <div className="text-2xs text-muted" style={{ marginTop: '2px' }}>
                                                                    DOB: {formatDate(item.dob)}
                                                                </div>
                                                            )}
                                                        </div>
                                                    </div>
                                                </td>

                                                <td>
                                                    <div style={{ fontWeight: 500, color: 'var(--text-primary)' }}>
                                                        {item.college}
                                                    </div>
                                                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginTop: '3px' }}>
                                                        <span className="text-xs text-muted">{item.department}</span>
                                                        <span className="onboarding-year-pill">Year {item.year}</span>
                                                    </div>
                                                </td>

                                                <td>
                                                    <div className="text-sm">
                                                        {item.location ? (
                                                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                                                                <Icon name="mapPin" size={13} className="text-muted" />
                                                                {item.location}
                                                            </span>
                                                        ) : (
                                                            <span className="text-muted text-xs">—</span>
                                                        )}
                                                    </div>
                                                </td>

                                                <td>
                                                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                                                        {item.linkedin ? (
                                                            <a
                                                                href={item.linkedin.startsWith('http') ? item.linkedin : `https://${item.linkedin}`}
                                                                target="_blank"
                                                                rel="noreferrer"
                                                                className="onboarding-link-pill onboarding-link-pill--linkedin"
                                                                title="Open LinkedIn profile"
                                                            >
                                                                <Icon name="linkedin" size={13} />
                                                                LinkedIn
                                                            </a>
                                                        ) : (
                                                            <span className="text-muted text-xs">—</span>
                                                        )}

                                                        {item.github && (
                                                            <a
                                                                href={item.github.startsWith('http') ? item.github : `https://${item.github}`}
                                                                target="_blank"
                                                                rel="noreferrer"
                                                                className="onboarding-link-pill onboarding-link-pill--github"
                                                                title="Open GitHub profile"
                                                            >
                                                                <Icon name="github" size={13} />
                                                                GitHub
                                                            </a>
                                                        )}
                                                    </div>
                                                </td>

                                                <td>
                                                    <div className="text-sm" style={{ fontWeight: 500 }}>
                                                        {formatDate(item.created_at)}
                                                    </div>
                                                    <div className="text-2xs text-muted">
                                                        {item.created_at ? new Date(item.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''}
                                                    </div>
                                                </td>

                                                <td>
                                                    {item.status === 'pending' && (
                                                        <Badge variant="amber">Waiting for Onboard</Badge>
                                                    )}
                                                    {item.status === 'onboarded' && (
                                                        <Badge variant="green">Onboarded into Roster</Badge>
                                                    )}
                                                    {item.status === 'rejected' && (
                                                        <Badge variant="neutral">Rejected</Badge>
                                                    )}
                                                </td>

                                                <td style={{ textAlign: 'right' }}>
                                                    {item.status === 'pending' && (
                                                        <div style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                                                            <Button
                                                                size="sm"
                                                                variant="primary"
                                                                icon="check"
                                                                onClick={() => setOnboardingCandidate(item)}
                                                            >
                                                                Onboard Intern
                                                            </Button>
                                                            <IconButton
                                                                label="Reject applicant"
                                                                icon="userX"
                                                                variant="ghost"
                                                                onClick={() => setConfirmRejectCandidate(item)}
                                                            />
                                                            <IconButton
                                                                label="Delete submission"
                                                                icon="trash"
                                                                variant="ghost"
                                                                onClick={() => setConfirmDeleteCandidate(item)}
                                                            />
                                                        </div>
                                                    )}
                                                    {item.status === 'onboarded' && (
                                                        <Button
                                                            size="sm"
                                                            variant="ghost"
                                                            icon="users"
                                                            onClick={() => {
                                                                setSearchParams({ q: item.email });
                                                            }}
                                                        >
                                                            Find in Directory
                                                        </Button>
                                                    )}
                                                    {item.status === 'rejected' && (
                                                        <IconButton
                                                            label="Delete submission"
                                                            icon="trash"
                                                            variant="ghost"
                                                            onClick={() => setConfirmDeleteCandidate(item)}
                                                        />
                                                    )}
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        )}
                    </Card>
                </>
            ) : (
                <>
                    {/* ---------------- Summary ---------------- */}
                    <div className="stat-grid">
                        <StatCard
                            label="Total"
                            value={formatNumber(stats.total)}
                            icon="users"
                            tint="brand"
                            loading={loading}
                        />
                        <StatCard
                            label="Active"
                            value={formatNumber(stats.active)}
                            icon="userCheck"
                            tint="green"
                            loading={loading}
                        />
                        <StatCard
                            label="Completed"
                            value={formatNumber(stats.completed)}
                            icon="checkCircle"
                            tint="brand"
                            loading={loading}
                        />
                        <StatCard
                            label="Pending verification"
                            value={formatNumber(stats.pending)}
                            icon="clock"
                            tint="amber"
                            loading={loading}
                        />
                    </div>

                    {/* ---------------- Filters ---------------- */}
                    <div className="interns-views">
                        <div className="segmented" role="group" aria-label="Which interns to show">
                            {[
                                { value: 'Active', label: 'Active', count: stats.active },
                                { value: 'Extended', label: 'In Extension', count: stats.extended },
                                { value: 'Completed', label: 'Completed', count: stats.completed },
                                { value: 'Terminated', label: 'Terminated', count: stats.terminated },
                                { value: 'All', label: 'Everyone', count: stats.total },
                            ].map((view) => (
                                <button
                                    key={view.value}
                                    type="button"
                                    className="segmented__item"
                                    aria-pressed={status === view.value}
                                    onClick={() => setFilter('status', view.value)}
                                >
                                    {view.label}
                                    <span className="segmented__count">{view.count}</span>
                                </button>
                            ))}
                        </div>
                    </div>

                    <div className="toolbar">
                <Input
                    icon="search"
                    type="search"
                    placeholder="Search name, email, ID, college, mentor…"
                    value={searchInput}
                    onChange={(event) => setSearchInput(event.target.value)}
                    fieldClassName="toolbar__search"
                    aria-label="Search interns"
                />

                <div className="toolbar__filters">

                    <Select
                        value={department}
                        onChange={(event) => setFilter('department', event.target.value)}
                        aria-label="Filter by department"
                        options={['All', ...departments].map((value) => ({
                            value,
                            label: value === 'All' ? 'All departments' : value,
                        }))}
                    />

                    {modes.length > 0 && (
                        <Select
                            value={mode}
                            onChange={(event) => setFilter('mode', event.target.value)}
                            aria-label="Filter by mode"
                            options={['All', ...modes].map((value) => ({
                                value,
                                label: value === 'All' ? 'All modes' : value,
                            }))}
                        />
                    )}

                    <Select
                        value={verification}
                        onChange={(event) => setFilter('verification', event.target.value)}
                        aria-label="Filter by verification status"
                        options={['All', ...VERIFICATION_STATUS].map((value) => ({
                            value,
                            label: value === 'All' ? 'Any verification' : value,
                        }))}
                    />

                    {activeFilters > 0 && (
                        <Button
                            variant="ghost"
                            icon="x"
                            onClick={() => {
                                setSearchInput('');
                                setSearchParams({});
                            }}
                        >
                            Clear ({activeFilters})
                        </Button>
                    )}
                </div>
            </div>

            {/* ---------------- Table ---------------- */}
            <Card>
                {loading ? (
                    <LoadingBlock label="Loading interns…" />
                ) : error ? (
                    <ErrorState error={error} onRetry={reload} />
                ) : records.length === 0 ? (
                    <EmptyState
                        icon="users"
                        title="No interns yet"
                        message="Intern records you create will be listed here."
                        action={
                            isAdmin && (
                                <Button
                                    variant="primary"
                                    icon="plus"
                                    onClick={() => setSearchParams({ new: '1' })}
                                >
                                    Add the first intern
                                </Button>
                            )
                        }
                    />
                ) : filtered.length === 0 ? (
                    <EmptyState
                        icon="search"
                        title="No matches"
                        message="No intern matches the current search and filters."
                        action={
                            <Button
                                variant="secondary"
                                icon="refresh"
                                onClick={() => {
                                    setSearchInput('');
                                    setSearchParams({});
                                }}
                            >
                                Clear filters
                            </Button>
                        }
                    />
                ) : (
                    <>
                        <div className="table-scroll">
                            <table className="table">
                                <thead>
                                    <tr>
                                        <SortHeader column="name" sort={sort} onSort={setSort}>
                                            Intern
                                        </SortHeader>
                                        <SortHeader
                                            column="intern_id"
                                            sort={sort}
                                            onSort={setSort}
                                        >
                                            ID
                                        </SortHeader>
                                        <SortHeader
                                            column="department"
                                            sort={sort}
                                            onSort={setSort}
                                        >
                                            Department
                                        </SortHeader>
                                        <SortHeader
                                            column="start_date"
                                            sort={sort}
                                            onSort={setSort}
                                        >
                                            Started
                                        </SortHeader>
                                        <SortHeader
                                            column="status"
                                            sort={sort}
                                            onSort={setSort}
                                        >
                                            Status
                                        </SortHeader>
                                        <th scope="col" style={{ textAlign: 'right' }}>
                                            Actions
                                        </th>
                                    </tr>
                                </thead>

                                <tbody>
                                    {paged.map((intern) => (
                                        <tr key={intern.id}>
                                            <td>
                                                <button
                                                    type="button"
                                                    className="cell-person cell-person--link"
                                                    onClick={() =>
                                                        navigate(
                                                            `/dashboard/interns/${intern.id}`,
                                                        )
                                                    }
                                                >
                                                    <Avatar name={intern.name} size="sm" />
                                                    <div>
                                                        <span className="table__primary">
                                                            {orEmpty(intern.name)}
                                                        </span>
                                                        <small>{orEmpty(intern.email)}</small>
                                                    </div>
                                                </button>
                                            </td>

                                            <td className="mono">
                                                {orEmpty(intern.intern_id)}
                                            </td>
                                            <td>{orEmpty(intern.department)}</td>
                                            <td>
                                                <div>{formatDate(intern.start_date)}</div>
                                                {intern.is_extended && (
                                                    <small
                                                        style={{
                                                            display: 'inline-flex',
                                                            alignItems: 'center',
                                                            gap: '0.25rem',
                                                            color: '#b45309',
                                                            fontWeight: 600,
                                                            fontSize: '0.72rem',
                                                            marginTop: '2px',
                                                            background: 'rgba(245, 158, 11, 0.1)',
                                                            padding: '1px 6px',
                                                            borderRadius: '4px',
                                                        }}
                                                        title={intern.original_end_date ? `Original: ${formatDate(intern.original_end_date)}` : 'Internship Extended'}
                                                    >
                                                        <Icon name="clock" size={10} />
                                                        Extended to {formatDate(intern.end_date)}
                                                    </small>
                                                )}
                                            </td>
                                            <td>
                                                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.35rem', alignItems: 'flex-start' }}>
                                                    <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap', alignItems: 'center' }}>
                                                        <StatusBadge status={intern.status} />
                                                        {intern.is_extended && (
                                                            <Badge
                                                                variant="warning"
                                                                dot
                                                                icon="clock"
                                                                style={{ fontSize: '0.7rem', fontWeight: 700 }}
                                                                title={intern.extension_reason ? `Reason: ${intern.extension_reason}` : 'Extension Period'}
                                                            >
                                                                Extension Period
                                                            </Badge>
                                                        )}
                                                        {Boolean(intern.lor) && (
                                                            <Badge
                                                                variant="info"
                                                                dot
                                                                icon="scroll"
                                                                style={{ fontSize: '0.7rem', fontWeight: 600, cursor: 'pointer' }}
                                                                title="Letter of Recommendation Issued (Click to view)"
                                                                onClick={() => setViewingLor(intern)}
                                                            >
                                                                LOR Issued
                                                            </Badge>
                                                        )}
                                                    </div>
                                                    {intern.status !== 'Terminated' && (
                                                        (intern.verification_status || '').toLowerCase() === 'verified' ? (
                                                            <Badge variant="success" dot style={{ fontSize: '0.7rem' }}>Verified</Badge>
                                                        ) : intern.submission_status === 'Submitted' || Boolean(intern.intern_photo && intern.internship_document) ? (
                                                            <Badge variant="brand" dot style={{ fontSize: '0.7rem' }}>Submitted</Badge>
                                                        ) : (
                                                            <Badge variant="warning" dot style={{ fontSize: '0.7rem' }}>Pending to receive</Badge>
                                                        )
                                                    )}
                                                </div>
                                            </td>

                                            <td>
                                                <div className="table__actions">
                                                    <IconButton
                                                        icon="eye"
                                                        label={`View ${intern.name}`}
                                                        onClick={() =>
                                                            navigate(
                                                                `/dashboard/interns/${intern.id}`,
                                                            )
                                                        }
                                                    />
                                                    {Boolean(intern.lor) && (
                                                        <IconButton
                                                            icon="scroll"
                                                            label={`View Letter of Recommendation for ${intern.name}`}
                                                            onClick={() => setViewingLor(intern)}
                                                        />
                                                    )}

                                                    <IconButton
                                                        icon="link"
                                                        label={`Copy collection form link for ${intern.name}`}
                                                        disabled={intern.status === 'Terminated'}
                                                        onClick={async () => {
                                                            if (intern.status === 'Terminated') return;
                                                            const url = `${window.location.origin}/submit-documents/${encodeURIComponent(intern.intern_id || intern.email || intern.id)}`;
                                                            try {
                                                                await navigator.clipboard.writeText(url);
                                                                toast.success('Collection link copied', url);
                                                            } catch {
                                                                toast.error('Could not copy link');
                                                            }
                                                        }}
                                                    />

                                                    {isAdmin && (
                                                        <>
                                                            {intern.status === 'Terminated' ? (
                                                                <IconButton
                                                                    icon="refresh"
                                                                    label={`Revert termination for ${intern.name}`}
                                                                    disabled={
                                                                        changingStatus === intern.id
                                                                    }
                                                                    onClick={() =>
                                                                        toggleCompleted(intern)
                                                                    }
                                                                />
                                                            ) : (
                                                                <>
                                                                    <IconButton
                                                                        icon={
                                                                            intern.status === 'Completed'
                                                                                ? 'refresh'
                                                                                : 'checkCircle'
                                                                        }
                                                                        label={
                                                                            intern.status === 'Completed'
                                                                                ? `Move ${intern.name} back to active`
                                                                                : `Mark ${intern.name} completed`
                                                                        }
                                                                        disabled={
                                                                            changingStatus === intern.id
                                                                        }
                                                                        onClick={() =>
                                                                            toggleCompleted(intern)
                                                                        }
                                                                    />
                                                                    {intern.status !== 'Completed' && (
                                                                        <IconButton
                                                                            icon="xCircle"
                                                                            tone="danger"
                                                                            label={`Terminate ${intern.name}`}
                                                                            disabled={
                                                                                changingStatus === intern.id
                                                                            }
                                                                            onClick={() =>
                                                                                handleTerminate(intern)
                                                                            }
                                                                        />
                                                                    )}
                                                                </>
                                                            )}
                                                            <IconButton
                                                                icon="calendar"
                                                                label={`Extend duration for ${intern.name}`}
                                                                disabled={intern.status === 'Terminated'}
                                                                onClick={() =>
                                                                    setExtending(intern)
                                                                }
                                                            />
                                                            <IconButton
                                                                icon="edit"
                                                                label={`Edit ${intern.name}`}
                                                                onClick={() =>
                                                                    setEditing(intern)
                                                                }
                                                            />
                                                            <IconButton
                                                                icon="trash"
                                                                tone="danger"
                                                                label={`Delete ${intern.name}`}
                                                                onClick={() =>
                                                                    setConfirmDelete(intern)
                                                                }
                                                            />
                                                        </>
                                                    )}
                                                </div>
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>

                        <Pagination
                            page={page}
                            pageSize={pageSize}
                            totalItems={filtered.length}
                            onPageChange={setPage}
                            onPageSizeChange={(size) =>
                                setSearchParams((params) => {
                                    const next = new URLSearchParams(params);
                                    next.set('size', String(size));
                                    next.delete('page');
                                    return next;
                                })
                            }
                            pageSizes={PAGE_SIZES}
                        />
                    </>
                )}
            </Card>
            </>
            )}

            {/* ---------------- Create / edit / onboard ---------------- */}
            {showForm && (
                <InternFormModal
                    intern={editing}
                    onboardingSubmission={onboardingCandidate}
                    onClose={handleFormModalClose}
                    onSaved={handleFormModalSaved}
                />
            )}

            {/* ---------------- Extend duration ---------------- */}
            {extending && (
                <ExtendInternModal
                    intern={extending}
                    onClose={() => setExtending(null)}
                    onExtended={() => {
                        setExtending(null);
                        reload();
                    }}
                />
            )}

            {/* ---------------- View Letter of Recommendation ---------------- */}
            {viewingLor && (
                <LorViewerModal
                    internId={viewingLor.id}
                    internName={viewingLor.name}
                    onClose={() => setViewingLor(null)}
                    onUpdated={reload}
                />
            )}

            {/* ---------------- Delete intern confirmation ---------------- */}
            <Modal
                open={confirmDelete !== null}
                onClose={() => setConfirmDelete(null)}
                title="Delete this intern?"
                size="sm"
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setConfirmDelete(null)}>
                            Cancel
                        </Button>
                        <Button
                            variant="danger"
                            icon="trash"
                            loading={deleting}
                            onClick={handleDelete}
                        >
                            Delete intern
                        </Button>
                    </>
                }
            >
                <p>
                    <strong>{confirmDelete?.name}</strong> and their record will be removed
                    permanently. Certificates and letters already issued to them are not
                    deleted, but they will no longer resolve to an intern.
                </p>
                <p style={{ marginTop: 'var(--space-3)', color: 'var(--text-muted)' }}>
                    This cannot be undone.
                </p>
            </Modal>

            {/* ---------------- Reject candidate modal ---------------- */}
            <Modal
                open={confirmRejectCandidate !== null}
                onClose={() => setConfirmRejectCandidate(null)}
                title="Reject candidate application?"
                size="sm"
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setConfirmRejectCandidate(null)}>
                            Cancel
                        </Button>
                        <Button
                            variant="danger"
                            icon="xCircle"
                            loading={rejectingCandidate}
                            onClick={handleRejectCandidate}
                        >
                            Reject Candidate
                        </Button>
                    </>
                }
            >
                <p>
                    Reject application for <strong>{confirmRejectCandidate?.name}</strong>?
                    They will be marked as rejected in the bin and will not be onboarded to the active interns roster.
                </p>
            </Modal>

            {/* ---------------- Delete submission modal ---------------- */}
            <Modal
                open={confirmDeleteCandidate !== null}
                onClose={() => setConfirmDeleteCandidate(null)}
                title="Delete onboarding submission?"
                size="sm"
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setConfirmDeleteCandidate(null)}>
                            Cancel
                        </Button>
                        <Button
                            variant="danger"
                            icon="trash"
                            loading={deletingCandidate}
                            onClick={handleDeleteCandidateSubmission}
                        >
                            Delete Submission
                        </Button>
                    </>
                }
            >
                <p>
                    Permanently delete the submission from <strong>{confirmDeleteCandidate?.name}</strong> ({confirmDeleteCandidate?.email})?
                    This record will be completely removed from the onboarding bin.
                </p>
            </Modal>
        </div>
    );
}
