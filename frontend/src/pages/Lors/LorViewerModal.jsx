import { useEffect, useState, useRef } from 'react';
import Modal from '../../components/ui/Modal';
import Button from '../../components/ui/Button';
import { Alert, LoadingBlock } from '../../components/ui/Display';
import { useToast } from '../../components/ui/Toast';
import { useAuth } from '../../context/AuthContext';
import { getLor, deleteLor, uploadLorCanvas, getLorDownloadUrl } from '../../services/lors';

import OfficialLor from '../../components/OfficialLor';

/**
 * Dedicated LOR Viewer Modal.
 * Shows high-res Official LOR with Print, Download PDF, Live Inline Editing, and Revoke options.
 */
export default function LorViewerModal({ internId, internName, onClose, onUpdated }) {
    const { user } = useAuth();
    const isAdmin = user?.role === 'admin';
    const toast = useToast();

    const [lorData, setLorData] = useState(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);
    const [revoking, setRevoking] = useState(false);
    const [showRevokeConfirm, setShowRevokeConfirm] = useState(false);

    useEffect(() => {
        if (!internId) return;

        let isCancelled = false;
        setLoading(true);

        getLor(internId)
            .then((data) => {
                if (!isCancelled) setLorData(data);
            })
            .catch((err) => {
                if (!isCancelled) setError(err);
            })
            .finally(() => {
                if (!isCancelled) setLoading(false);
            });

        return () => {
            isCancelled = true;
        };
    }, [internId]);

    const handleRevoke = async () => {
        setRevoking(true);
        try {
            await deleteLor(internId);
            toast.success('LOR Revoked', 'Letter of recommendation removed for this intern.');
            setShowRevokeConfirm(false);
            if (onUpdated) onUpdated();
            onClose();
        } catch (err) {
            toast.error('Could not revoke LOR', err?.message);
        } finally {
            setRevoking(false);
        }
    };

    return (
        <Modal
            open
            onClose={onClose}
            size="lg"
            title={`Letter of Recommendation — ${internName || 'Intern'}`}
            description="Official recommendation letter generated with ProEduvate's certified template."
            footer={
                <div style={{ display: 'flex', justifyContent: 'space-between', width: '100%', alignItems: 'center' }}>
                    <div>
                        {isAdmin && (
                            <Button
                                variant="danger"
                                icon="trash"
                                size="sm"
                                onClick={() => setShowRevokeConfirm(true)}
                            >
                                Revoke LOR
                            </Button>
                        )}
                    </div>
                    <Button variant="secondary" onClick={onClose}>
                        Close
                    </Button>
                </div>
            }
        >
            {loading ? (
                <LoadingBlock label="Loading recommendation letter…" />
            ) : error ? (
                <Alert variant="danger">
                    Failed to load LOR: {error?.message || 'Record not found.'}
                </Alert>
            ) : lorData ? (
                <div>
                    <OfficialLor
                        internId={internId}
                        internName={lorData.intern_name}
                        domain={lorData.domain || lorData.internship_role}
                        startDate={lorData.start_date}
                        endDate={lorData.end_date}
                        referenceNumber={lorData.reference_number}
                        issueDate={lorData.issue_date}
                        internIdCode={lorData.intern_code}
                        salutation={lorData.salutation}
                        paragraph1={lorData.paragraph1}
                        paragraph2={lorData.paragraph2}
                        paragraph3={lorData.paragraph3}
                        paragraph4={lorData.paragraph4}
                        isFrozen={Boolean(lorData.is_frozen)}
                        showControls={true}
                        showFreezeControl={isAdmin}
                        allowInlineEdit={isAdmin && !lorData.is_frozen}
                        downloadUrl={getLorDownloadUrl(internId)}
                        onFreezeChange={() => {
                            getLor(internId).then(setLorData).catch(() => {});
                            if (onUpdated) onUpdated();
                        }}
                    />
                </div>
            ) : null}

            {showRevokeConfirm && (
                <Modal
                    open
                    onClose={() => setShowRevokeConfirm(false)}
                    title="Revoke Letter of Recommendation?"
                    description={`Are you sure you want to revoke the LOR issued to ${internName || 'this intern'}? This will remove the letter from their profile.`}
                    footer={
                        <>
                            <Button
                                variant="ghost"
                                onClick={() => setShowRevokeConfirm(false)}
                                disabled={revoking}
                            >
                                Cancel
                            </Button>
                            <Button
                                variant="danger"
                                icon="trash"
                                loading={revoking}
                                onClick={handleRevoke}
                            >
                                Revoke Letter
                            </Button>
                        </>
                    }
                />
            )}
        </Modal>
    );
}
