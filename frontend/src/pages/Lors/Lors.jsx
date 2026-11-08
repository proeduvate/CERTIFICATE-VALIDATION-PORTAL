import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Button, { IconButton } from '../../components/ui/Button';
import { Input } from '../../components/ui/Field';
import {
    Avatar,
    Card,
    EmptyState,
    ErrorState,
    LoadingBlock,
    StatCard,
    StatusBadge,
} from '../../components/ui/Display';
import { Pagination, SortHeader } from '../../components/ui/Navigation';
import { DocumentViewerModal } from '../../components/DocumentPreview';
import { useAsync } from '../../hooks/useAsync';
import useDebounce from '../../hooks/useDebounce';
import { listLors } from '../../services/documents';
import { formatDate, formatNumber, orEmpty } from '../../lib/format';
import { PAGE_SIZES } from '../../config';
import { useAuth } from '../../context/AuthContext';
import LorFormModal from './LorFormModal';

import LorViewerModal from './LorViewerModal';

/**
 * Letters of recommendation.
 * Allows viewing, customizing, downloading, and issuing official recommendation letters.
 */
export default function Lors() {
    const navigate = useNavigate();
    const { user } = useAuth();
    const isAdmin = user?.role === 'admin';

    const { data, error, loading, reload } = useAsync(
        (signal) => listLors({ signal }),
        [],
    );

    const [search, setSearch] = useState('');
    const debounced = useDebounce(search, 250);
    const [sort, setSort] = useState({ column: 'intern_name', direction: 'asc' });
    const [page, setPage] = useState(1);
    const [pageSize, setPageSize] = useState(10);
    const [previewing, setPreviewing] = useState(null);
    const [viewingLor, setViewingLor] = useState(null);
    const [issuingLor, setIssuingLor] = useState(false);


    const records = useMemo(() => (Array.isArray(data) ? data : []), [data]);

    const filtered = useMemo(() => {
        const term = debounced.trim().toLowerCase();
        if (!term) return records;

        return records.filter((row) =>
            [row.intern_name, row.intern_code, row.department, row.mentor]
                .filter(Boolean)
                .some((field) => String(field).toLowerCase().includes(term)),
        );
    }, [records, debounced]);

    const sorted = useMemo(() => {
        const factor = sort.direction === 'asc' ? 1 : -1;

        return [...filtered].sort((a, b) => {
            const left = a[sort.column];
            const right = b[sort.column];

            if (left == null) return 1;
            if (right == null) return -1;

            if (sort.column === 'end_date') {
                return (new Date(left) - new Date(right)) * factor;
            }

            return (
                String(left).localeCompare(String(right), undefined, { numeric: true }) *
                factor
            );
        });
    }, [filtered, sort]);

    const paged = useMemo(
        () => sorted.slice((page - 1) * pageSize, page * pageSize),
        [sorted, page, pageSize],
    );

    const verified = records.filter(
        (row) => (row.verification_status ?? '').toLowerCase() === 'verified',
    ).length;

    const completed = records.filter((row) => row.status === 'Completed').length;

    return (
        <div className="page">
            <header className="page__header">
                <div>
                    <h1 className="page__title">Letters of recommendation</h1>
                    <p className="page__subtitle">
                        {loading
                            ? 'Loading letters…'
                            : `${formatNumber(filtered.length)} intern${filtered.length === 1 ? '' : 's'} with a letter on file`}
                    </p>
                </div>

                <div className="page__actions">
                    <Button variant="secondary" icon="refresh" onClick={reload}>
                        Refresh
                    </Button>
                    {isAdmin && (
                        <Button
                            variant="primary"
                            icon="scroll"
                            onClick={() => setIssuingLor(true)}
                        >
                            Issue LOR
                        </Button>
                    )}
                </div>
            </header>

            <div className="stat-grid">
                <StatCard
                    label="Letters on file"
                    value={formatNumber(records.length)}
                    icon="scroll"
                    tint="brand"
                    loading={loading}
                />
                <StatCard
                    label="On verified records"
                    value={formatNumber(verified)}
                    icon="shieldCheck"
                    tint="green"
                    loading={loading}
                    meta="Published publicly"
                />
                <StatCard
                    label="Awaiting verification"
                    value={formatNumber(records.length - verified)}
                    icon="clock"
                    tint="amber"
                    loading={loading}
                    meta="Not shown publicly"
                />
                <StatCard
                    label="Completed internships"
                    value={formatNumber(completed)}
                    icon="checkCircle"
                    tint="brand"
                    loading={loading}
                />
            </div>

            <div className="toolbar">
                <Input
                    icon="search"
                    type="search"
                    placeholder="Search by intern name, ID, reference no, department…"
                    value={search}
                    onChange={(event) => {
                        setSearch(event.target.value);
                        setPage(1);
                    }}
                    fieldClassName="toolbar__search"
                    aria-label="Search letters"
                />
            </div>

            <Card>
                {loading ? (
                    <LoadingBlock label="Loading letters…" />
                ) : error ? (
                    <ErrorState error={error} onRetry={reload} />
                ) : records.length === 0 ? (
                    <EmptyState
                        icon="scroll"
                        title="No letters issued yet"
                        message="Generate official recommendation letters matching ProEduvate's certified template."
                        action={
                            isAdmin ? (
                                <Button
                                    variant="primary"
                                    icon="scroll"
                                    onClick={() => setIssuingLor(true)}
                                >
                                    Issue First LOR
                                </Button>
                            ) : null
                        }
                    />
                ) : filtered.length === 0 ? (
                    <EmptyState
                        icon="search"
                        title="No matches"
                        message={`No intern with a letter matches “${debounced}”.`}
                        action={
                            <Button
                                variant="secondary"
                                icon="x"
                                onClick={() => setSearch('')}
                            >
                                Clear search
                            </Button>
                        }
                    />
                ) : (
                    <>
                        <div className="table-scroll">
                            <table className="table">
                                <thead>
                                    <tr>
                                        <SortHeader
                                            column="intern_name"
                                            sort={sort}
                                            onSort={setSort}
                                        >
                                            Intern
                                        </SortHeader>
                                        <th>Ref No.</th>
                                        <SortHeader
                                            column="department"
                                            sort={sort}
                                            onSort={setSort}
                                        >
                                            Department
                                        </SortHeader>
                                        <SortHeader
                                            column="mentor"
                                            sort={sort}
                                            onSort={setSort}
                                        >
                                            Mentor
                                        </SortHeader>
                                        <SortHeader
                                            column="end_date"
                                            sort={sort}
                                            onSort={setSort}
                                        >
                                            Ended
                                        </SortHeader>
                                        <SortHeader
                                            column="verification_status"
                                            sort={sort}
                                            onSort={setSort}
                                        >
                                            Verification
                                        </SortHeader>
                                        <th scope="col" style={{ textAlign: 'right' }}>
                                            Letter
                                        </th>
                                    </tr>
                                </thead>

                                <tbody>
                                    {paged.map((row) => (
                                        <tr key={row.intern_id}>
                                            <td>
                                                <button
                                                    type="button"
                                                    className="cell-person cell-person--link"
                                                    onClick={() =>
                                                        navigate(
                                                            `/dashboard/interns/${row.intern_id}`,
                                                        )
                                                    }
                                                >
                                                    <Avatar
                                                        name={row.intern_name}
                                                        size="sm"
                                                    />
                                                    <div>
                                                        <span className="table__primary">
                                                            {orEmpty(row.intern_name)}
                                                        </span>
                                                        <small className="mono">
                                                            {orEmpty(row.intern_code)}
                                                        </small>
                                                    </div>
                                                </button>
                                            </td>

                                            <td className="mono" style={{ fontWeight: 600, fontSize: '0.85rem' }}>
                                                <div>{orEmpty(row.reference_number, `PRO/INT/LOR/${String(row.intern_id).padStart(3, '0')}`)}</div>
                                                {row.is_frozen ? (
                                                    <span style={{ display: 'inline-block', fontSize: '0.68rem', color: '#059669', background: '#ecfdf5', padding: '1px 6px', borderRadius: '4px', fontWeight: 600, marginTop: '2px' }}>
                                                        Frozen
                                                    </span>
                                                ) : (
                                                    <span style={{ display: 'inline-block', fontSize: '0.68rem', color: '#64748b', background: '#f1f5f9', padding: '1px 6px', borderRadius: '4px', fontWeight: 500, marginTop: '2px' }}>
                                                        Dynamic
                                                    </span>
                                                )}
                                            </td>

                                            <td>{orEmpty(row.department)}</td>
                                            <td>{orEmpty(row.mentor)}</td>
                                            <td>{formatDate(row.end_date)}</td>
                                            <td>
                                                <StatusBadge
                                                    status={row.verification_status}
                                                />
                                            </td>

                                            <td>
                                                <div className="table__actions">
                                                    <Button
                                                        variant="primary"
                                                        size="sm"
                                                        icon="eye"
                                                        onClick={() => navigate(`/dashboard/lor/${row.intern_id}`)}
                                                    >
                                                        View LOR
                                                    </Button>
                                                    <IconButton
                                                        icon="user"
                                                        label={`Open ${row.intern_name}'s record`}
                                                        onClick={() =>
                                                            navigate(
                                                                `/dashboard/interns/${row.intern_id}`,
                                                            )
                                                        }
                                                    />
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
                            onPageSizeChange={(size) => {
                                setPageSize(size);
                                setPage(1);
                            }}
                            pageSizes={PAGE_SIZES}
                        />
                    </>
                )}
            </Card>

            {issuingLor && (
                <LorFormModal
                    onClose={() => setIssuingLor(false)}
                    onSaved={() => {
                        setIssuingLor(false);
                        reload();
                    }}
                />
            )}

            {viewingLor && (
                <LorViewerModal
                    internId={viewingLor.intern_id}
                    internName={viewingLor.intern_name}
                    onClose={() => setViewingLor(null)}
                    onUpdated={() => {
                        reload();
                    }}
                />
            )}

            <DocumentViewerModal
                open={previewing !== null}
                onClose={() => setPreviewing(null)}
                path={previewing?.file_path}
                label="Letter of recommendation"
                meta={
                    previewing
                        ? `${previewing.intern_name ?? ''}${previewing.intern_code ? ` · ${previewing.intern_code}` : ''}`
                        : undefined
                }
            />
        </div>
    );
}

