import { useEffect, useState, useRef } from 'react';
import QRCode from 'qrcode';
import { toPng } from 'html-to-image';
import jsPDF from 'jspdf';
import Button from './ui/Button';
import Icon from './ui/Icon';
import { freezeLor, unfreezeLor, getLorImageUrl } from '../services/lors';
import './lor-official.css';

export function getOrdinalSuffix(day) {
    if (day > 3 && day < 21) return 'th';
    switch (day % 10) {
        case 1:
            return 'st';
        case 2:
            return 'nd';
        case 3:
            return 'rd';
        default:
            return 'th';
    }
}

export function formatOrdinalDate(dateStr) {
    if (!dateStr) return '';
    let dateObj;
    if (typeof dateStr === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(dateStr.trim())) {
        const [y, m, d] = dateStr.trim().split('-').map(Number);
        dateObj = new Date(y, m - 1, d);
    } else {
        dateObj = new Date(dateStr);
    }
    if (isNaN(dateObj.getTime())) return String(dateStr);

    const day = dateObj.getDate();
    const month = dateObj.toLocaleString('en-US', { month: 'long' });
    const year = dateObj.getFullYear();
    return `${day}${getOrdinalSuffix(day)} ${month} ${year}`;
}

export function formatLorDateRange(startDate, endDate) {
    if (!startDate && !endDate) return '21st January 2026 to 21st April 2026';
    const s = formatOrdinalDate(startDate);
    const e = formatOrdinalDate(endDate);
    if (s && e) return `${s} to ${e}`;
    return s || e || '';
}

export function formatLorIssueDate(dateVal) {
    if (!dateVal) return 'July 27, 2026';
    let dateObj;
    if (typeof dateVal === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(dateVal.trim())) {
        const [y, m, d] = dateVal.trim().split('-').map(Number);
        dateObj = new Date(y, m - 1, d);
    } else {
        dateObj = new Date(dateVal);
    }
    if (isNaN(dateObj.getTime())) return String(dateVal);

    const day = dateObj.getDate();
    const month = dateObj.toLocaleString('en-US', { month: 'long' });
    const year = dateObj.getFullYear();
    return `${month} ${day}, ${year}`;
}

export function cleanLorRefNumber(refStr, internId = 1) {
    if (!refStr) return `PRO/INT/LOR/${String(internId).padStart(3, '0')}`;
    let val = String(refStr).trim();
    // Strip redundant "Ref N.o:" prefix if present in the data string
    val = val.replace(/^(Ref\s*N[\.o]*\s*[:\-]?\s*)/i, '').trim();
    return val || `PRO/INT/LOR/${String(internId).padStart(3, '0')}`;
}

export function getDefaultLorParagraphs({ internName, domain, startDate, endDate }) {
    const name = internName || 'Selvi P';
    const dom = domain || 'UI / UX';
    const dateRange = formatLorDateRange(startDate, endDate);

    return {
        salutation: 'To Whom It May Concern,',
        paragraph1: `This is to formally recommend **${name}**, who completed an Internship Program at ProEduvate in the domain of **${dom}** during the period **${dateRange}**.`,
        paragraph2:
            'During the course of the internship, the intern consistently demonstrated strong technical skills, analytical thinking, and a keen willingness to learn. Their work was well-structured, practical, and reflected a clear understanding of real-world applications. The intern exhibited professionalism, punctuality, and a responsible attitude throughout the internship tenure.',
        paragraph3: `In addition, **${name}** showed commendable adaptability and active engagement in assigned tasks and discussions. Their ability to understand complex concepts and apply them effectively in projects was worthy. They also displayed good collaboration skills and a proactive approach toward problem-solving.`,
        paragraph4: `Based on their performance, dedication, and conduct, I am confident that **${name}** possesses the skills, discipline, and enthusiasm required to excel in future academic and professional pursuits. I strongly recommend them for higher studies, internships, or employment opportunities.`,
    };
}

/**
 * Parses markdown-style **bold** tags into React elements.
 */
function renderFormattedText(text) {
    if (!text) return null;
    const parts = text.split(/(\*\*.*?\*\*)/g);
    return parts.map((part, index) => {
        if (part.startsWith('**') && part.endsWith('**')) {
            return <strong key={index}>{part.slice(2, -2)}</strong>;
        }
        return part;
    });
}

/**
 * Official Letter of Recommendation (LOR) Component.
 * Faithfully matches sample_lor.jpg typography (Cambria) atop lor_template.jpg.
 * Supports inline editing, freezing, unfreezing, high-res canvas PDF download.
 */
export default function OfficialLor({
    internId,
    internName = 'Selvi P',
    domain = 'UI / UX',
    startDate = '2026-01-21',
    endDate = '2026-04-21',
    referenceNumber = 'PRO/INT/LOR/001',
    issueDate = '2026-07-27',
    internIdCode = '',
    verificationUrl = '',
    salutation: customSalutation,
    paragraph1: customP1,
    paragraph2: customP2,
    paragraph3: customP3,
    paragraph4: customP4,
    compact = false,
    showControls = false,
    showFreezeControl = false,
    isFrozen: initialIsFrozen = false,
    downloadUrl = null,
    onSaveContent = null,
    onFreezeChange = null,
    allowInlineEdit = false,
}) {
    const defaults = getDefaultLorParagraphs({ internName, domain, startDate, endDate });

    const [salutation, setSalutation] = useState(customSalutation || defaults.salutation);
    const [paragraph1, setParagraph1] = useState(customP1 || defaults.paragraph1);
    const [paragraph2, setParagraph2] = useState(customP2 || defaults.paragraph2);
    const [paragraph3, setParagraph3] = useState(customP3 || defaults.paragraph3);
    const [paragraph4, setParagraph4] = useState(customP4 || defaults.paragraph4);

    const [recipientName, setRecipientName] = useState(internName || 'Selvi P');
    const [refNo, setRefNo] = useState(cleanLorRefNumber(referenceNumber, internId));
    const [formattedDate, setFormattedDate] = useState(formatLorIssueDate(issueDate));

    const [isEditing, setIsEditing] = useState(false);
    const [isFrozen, setIsFrozen] = useState(initialIsFrozen);
    const [freezing, setFreezing] = useState(false);
    const [downloading, setDownloading] = useState(false);
    const [qrDataUrl, setQrDataUrl] = useState('');
    const lorCardRef = useRef(null);

    useEffect(() => {
        setIsFrozen(initialIsFrozen);
    }, [initialIsFrozen]);

    // Sync when props change
    useEffect(() => {
        setRecipientName(internName || 'Selvi P');
        const d = getDefaultLorParagraphs({ internName, domain, startDate, endDate });
        if (!customSalutation) setSalutation(d.salutation);
        if (!customP1) setParagraph1(d.paragraph1);
        if (!customP2) setParagraph2(d.paragraph2);
        if (!customP3) setParagraph3(d.paragraph3);
        if (!customP4) setParagraph4(d.paragraph4);
    }, [internName, domain, startDate, endDate, customSalutation, customP1, customP2, customP3, customP4]);

    useEffect(() => {
        if (referenceNumber) {
            setRefNo(cleanLorRefNumber(referenceNumber, internId));
        }
    }, [referenceNumber, internId]);

    useEffect(() => {
        if (issueDate) setFormattedDate(formatLorIssueDate(issueDate));
    }, [issueDate]);

    const targetUrl =
        verificationUrl ||
        `${window.location.origin}/verify/${encodeURIComponent(internIdCode || refNo)}`;

    useEffect(() => {
        QRCode.toDataURL(targetUrl, {
            width: 220,
            margin: 1,
            color: { dark: '#000000', light: '#ffffff' },
        })
            .then(setQrDataUrl)
            .catch((err) => console.error('Failed to generate LOR QR code', err));
    }, [targetUrl]);

    const handlePrint = () => {
        window.print();
    };

    /**
     * Freeze LOR:
     * Captures current on-screen preview card and sends image payload to backend DB.
     */
    const handleFreeze = async () => {
        if (!internId || freezing) return;
        setFreezing(true);
        try {
            if (lorCardRef.current) {
                const pngDataUrl = await toPng(lorCardRef.current, {
                    pixelRatio: 3,
                    cacheBust: true,
                });

                await freezeLor(internId, {
                    image_data_url: pngDataUrl,
                    recipient_name: recipientName,
                    reference_number: refNo,
                    issue_date: issueDate,
                    salutation,
                    paragraph1,
                    paragraph2,
                    paragraph3,
                    paragraph4,
                });

                setIsFrozen(true);
                setIsEditing(false);
                if (onFreezeChange) onFreezeChange(true);
            }
        } catch (err) {
            console.error('Failed to freeze LOR:', err);
            alert('Failed to freeze LOR. Please try again.');
        } finally {
            setFreezing(false);
        }
    };

    /**
     * Unfreeze LOR:
     * Unfreezes record and returns to dynamic editable rendering mode.
     */
    const handleUnfreeze = async () => {
        if (!internId || freezing) return;
        setFreezing(true);
        try {
            await unfreezeLor(internId);
            setIsFrozen(false);
            if (onFreezeChange) onFreezeChange(false);
        } catch (err) {
            console.error('Failed to unfreeze LOR:', err);
            alert('Failed to unfreeze LOR.');
        } finally {
            setFreezing(false);
        }
    };

    const handleDownloadPDF = async () => {
        if (downloading) return;
        setDownloading(true);

        try {
            if (isFrozen && downloadUrl) {
                window.open(downloadUrl, '_blank');
                return;
            }

            if (lorCardRef.current) {
                const pngDataUrl = await toPng(lorCardRef.current, {
                    pixelRatio: 3,
                    cacheBust: true,
                });

                const pdf = new jsPDF({
                    orientation: 'portrait',
                    unit: 'mm',
                    format: 'a4',
                });

                pdf.addImage(pngDataUrl, 'PNG', 0, 0, 210, 297);
                const safeName = (refNo || 'LOR').replace(/[\/\\]/g, '_');
                pdf.save(`${safeName}.pdf`);
            }
        } catch (err) {
            console.error('LOR PDF Download failed:', err);
            if (downloadUrl) {
                window.open(downloadUrl, '_blank');
            } else {
                handlePrint();
            }
        } finally {
            setDownloading(false);
        }
    };

    const handleSaveEdits = async () => {
        setIsEditing(false);
        if (onSaveContent) {
            await onSaveContent({
                salutation,
                paragraph1,
                paragraph2,
                paragraph3,
                paragraph4,
                referenceNumber: refNo,
                recipientName,
            });
        }
    };

    const displayRefNo = cleanLorRefNumber(refNo, internId);

    return (
        <div className={`official-lor-wrapper${compact ? ' official-lor-wrapper--compact' : ''}`}>
            {showControls && (
                <div className="official-lor-controls no-print">
                    <div className="official-lor-controls__left">
                        {isFrozen && (
                            <span
                                style={{
                                    display: 'inline-flex',
                                    alignItems: 'center',
                                    gap: '0.35rem',
                                    fontSize: '0.78rem',
                                    fontWeight: 700,
                                    color: '#059669',
                                    backgroundColor: '#ecfdf5',
                                    padding: '0.25rem 0.65rem',
                                    borderRadius: '9999px',
                                    border: '1px solid #a7f3d0',
                                }}
                            >
                                <Icon name="lock" size={13} />
                                LOR Frozen
                            </span>
                        )}
                        {!isFrozen && (
                            <span
                                style={{
                                    display: 'inline-flex',
                                    alignItems: 'center',
                                    gap: '0.35rem',
                                    fontSize: '0.78rem',
                                    fontWeight: 600,
                                    color: '#475569',
                                    backgroundColor: '#f1f5f9',
                                    padding: '0.25rem 0.65rem',
                                    borderRadius: '9999px',
                                }}
                            >
                                <Icon name="unlock" size={13} />
                                Dynamic Template
                            </span>
                        )}
                    </div>

                    {showFreezeControl && (
                        <>
                            {isFrozen ? (
                                <Button
                                    variant="secondary"
                                    icon="unlock"
                                    loading={freezing}
                                    onClick={handleUnfreeze}
                                >
                                    Unfreeze LOR
                                </Button>
                            ) : (
                                <Button
                                    variant="warning"
                                    icon="lock"
                                    loading={freezing}
                                    onClick={handleFreeze}
                                >
                                    Freeze LOR
                                </Button>
                            )}
                        </>
                    )}

                    {allowInlineEdit && !isFrozen && (
                        <Button
                            variant={isEditing ? 'primary' : 'secondary'}
                            icon={isEditing ? 'check' : 'edit'}
                            onClick={() => (isEditing ? handleSaveEdits() : setIsEditing(true))}
                        >
                            {isEditing ? 'Save Changes' : 'Edit Text'}
                        </Button>
                    )}

                    <Button variant="ghost" icon="printer" onClick={handlePrint}>
                        Print
                    </Button>
                    <Button
                        variant="primary"
                        icon="download"
                        loading={downloading}
                        onClick={handleDownloadPDF}
                    >
                        Download PDF
                    </Button>
                </div>
            )}

            {isEditing && !isFrozen && (
                <div
                    className="no-print"
                    style={{
                        width: '100%',
                        maxWidth: '800px',
                        marginBottom: '1.25rem',
                        padding: '1.25rem',
                        background: 'var(--bg-surface, #ffffff)',
                        border: '1px solid var(--border-subtle, #e2e8f0)',
                        borderRadius: '0.75rem',
                        boxShadow: 'var(--shadow-sm)',
                    }}
                >
                    <div
                        style={{
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'center',
                            marginBottom: '1rem',
                        }}
                    >
                        <h4
                            style={{
                                margin: 0,
                                fontWeight: 700,
                                fontSize: '0.95rem',
                                color: 'var(--text-main, #0f172a)',
                            }}
                        >
                            Customize LOR Text (Supports **bold**)
                        </h4>
                        <div style={{ display: 'flex', gap: '0.5rem' }}>
                            <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => {
                                    const d = getDefaultLorParagraphs({
                                        internName,
                                        domain,
                                        startDate,
                                        endDate,
                                    });
                                    setSalutation(d.salutation);
                                    setParagraph1(d.paragraph1);
                                    setParagraph2(d.paragraph2);
                                    setParagraph3(d.paragraph3);
                                    setParagraph4(d.paragraph4);
                                }}
                            >
                                Reset Text
                            </Button>
                            <Button size="sm" variant="primary" icon="check" onClick={handleSaveEdits}>
                                Save
                            </Button>
                        </div>
                    </div>

                    <div
                        style={{
                            display: 'grid',
                            gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
                            gap: '1rem',
                            marginBottom: '1rem',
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
                                Recipient (Letter to:)
                            </label>
                            <input
                                type="text"
                                className="input"
                                value={recipientName}
                                onChange={(e) => setRecipientName(e.target.value)}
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
                                Reference Number
                            </label>
                            <input
                                type="text"
                                className="input"
                                value={refNo}
                                onChange={(e) => setRefNo(e.target.value)}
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
                                Issue Date
                            </label>
                            <input
                                type="text"
                                className="input"
                                value={formattedDate}
                                onChange={(e) => setFormattedDate(e.target.value)}
                            />
                        </div>
                    </div>

                    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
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
                                Paragraph 1 (Recommendation & Internship period)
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
                                Paragraph 2 (Skills, work quality, professionalism)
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
                                Paragraph 3 (Adaptability, collaboration, problem-solving)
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
                                Paragraph 4 (Conclusion & endorsement)
                            </label>
                            <textarea
                                className="input"
                                rows={3}
                                value={paragraph4}
                                onChange={(e) => setParagraph4(e.target.value)}
                            />
                        </div>
                    </div>
                </div>
            )}

            {/* Official Letter of Recommendation Card */}
            <div className="official-lor-card" ref={lorCardRef}>
                <img
                    src="/lor_template.jpg"
                    alt=""
                    className="official-lor__bg"
                    aria-hidden="true"
                />

                {isFrozen && (
                    <div className="official-lor__frozen-tag no-print">
                        <Icon name="lock" size={11} /> Frozen Official
                    </div>
                )}

                {/* Recipient under "Letter to:" */}
                <div className="official-lor__recipient">
                    <p className="official-lor__recipient-name">{recipientName}</p>
                </div>

                {/* Ref Number beside "Ref N.o:" */}
                <div className="official-lor__ref-number">
                    <span>{displayRefNo}</span>
                </div>

                {/* Date under "Date:" */}
                <div className="official-lor__issue-date">
                    <span>{formattedDate}</span>
                </div>

                {/* Body Content */}
                <div className="official-lor__body">
                    <p className="official-lor__salutation">{salutation}</p>
                    <p className="official-lor__p">{renderFormattedText(paragraph1)}</p>
                    <p className="official-lor__p">{renderFormattedText(paragraph2)}</p>
                    <p className="official-lor__p">{renderFormattedText(paragraph3)}</p>
                    <p className="official-lor__p">{renderFormattedText(paragraph4)}</p>
                </div>

                {/* Dynamic QR Code inside the scan box */}
                <div className="official-lor__qr-slot">
                    {qrDataUrl ? (
                        <img
                            src={qrDataUrl}
                            alt="Scan & Verify LOR"
                            className="official-lor__qr-img"
                        />
                    ) : (
                        <div className="official-lor__qr-placeholder" />
                    )}
                </div>
            </div>
        </div>
    );
}
