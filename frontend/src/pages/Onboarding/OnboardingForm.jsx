import { useState } from 'react';
import { Link } from 'react-router-dom';
import Button from '../../components/ui/Button';
import Icon from '../../components/ui/Icon';
import { Alert } from '../../components/ui/Display';
import { Input } from '../../components/ui/Field';
import { submitPublicOnboarding } from '../../services/onboarding';
import { APP } from '../../config';
import './onboarding.css';

export default function OnboardingForm() {
    const [form, setForm] = useState({
        name: '',
        email: '',
        mobile: '',
        dob: '',
        college: '',
        department: '',
        year: '2', // Default: 2nd year as number 2
        location: '',
        linkedin: '',
        github: '',
    });

    const [errors, setErrors] = useState({});
    const [formError, setFormError] = useState('');
    const [submitting, setSubmitting] = useState(false);
    const [submittedSuccess, setSubmittedSuccess] = useState(false);
    const [submittedData, setSubmittedData] = useState(null);

    const set = (key) => (e) => {
        const val = e.target.value;
        setForm((prev) => ({ ...prev, [key]: val }));
        if (errors[key]) {
            setErrors((prev) => ({ ...prev, [key]: undefined }));
        }
    };

    const handleYearSelect = (yr) => {
        setForm((prev) => ({ ...prev, year: String(yr) }));
        if (errors.year) {
            setErrors((prev) => ({ ...prev, year: undefined }));
        }
    };

    const validate = () => {
        const next = {};
        if (!form.name.trim()) next.name = 'Full name is required';
        if (!form.email.trim()) {
            next.email = 'Email address is required';
        } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim())) {
            next.email = 'Enter a valid email address';
        }

        if (!form.mobile.trim()) {
            next.mobile = 'Mobile number is required';
        } else if (form.mobile.replace(/\D/g, '').length < 8) {
            next.mobile = 'Enter a valid mobile number with at least 8 digits';
        }

        if (!form.college.trim()) next.college = 'Full college / university name is required';
        if (!form.department.trim()) next.department = 'Department / branch of study is required';
        if (!form.year.trim()) next.year = 'Please select or enter your current year of study (1, 2, 3, or 4)';

        setErrors(next);
        return Object.keys(next).length === 0;
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setFormError('');

        if (!validate()) {
            setFormError('Please fill in all required fields before submitting.');
            return;
        }

        setSubmitting(true);
        try {
            const payload = {
                name: form.name.trim(),
                email: form.email.trim().toLowerCase(),
                mobile: form.mobile.trim(),
                dob: form.dob || null,
                college: form.college.trim(),
                department: form.department.trim(),
                year: form.year.trim(),
                location: form.location.trim() || null,
                linkedin: form.linkedin.trim() || null,
                github: form.github.trim() || null,
            };

            const result = await submitPublicOnboarding(payload);
            setSubmittedData({
                name: payload.name,
                email: payload.email,
                id: result.id,
            });
            setSubmittedSuccess(true);
            window.scrollTo({ top: 0, behavior: 'smooth' });
        } catch (err) {
            setFormError(err?.message || 'Could not submit your details. Please check your network and try again.');
        } finally {
            setSubmitting(false);
        }
    };

    const handleReset = () => {
        setForm({
            name: '',
            email: '',
            mobile: '',
            dob: '',
            college: '',
            department: '',
            year: '2',
            location: '',
            linkedin: '',
            github: '',
        });
        setErrors({});
        setFormError('');
        setSubmittedSuccess(false);
        setSubmittedData(null);
    };

    if (submittedSuccess) {
        return (
            <div className="onboard-page">
                <div className="onboard-card onboard-success-card">
                    <div className="onboard-success-icon">
                        <Icon name="checkCircle" size={40} />
                    </div>
                    <h2 className="onboard-success-title">Onboarding Details Submitted!</h2>
                    <p className="onboard-success-desc">
                        Thank you, <strong>{submittedData?.name}</strong>! Your application has been successfully delivered to the ProEduvate administration onboarding queue.
                    </p>

                    <div className="onboard-success-info-box">
                        <h5>What happens next?</h5>
                        <ul>
                            <li>Our administrative team will review your submitted profile.</li>
                            <li>You will be assigned your official <strong>Intern ID</strong>, role, and mentor.</li>
                            <li>Once onboarded, your record will become active in the ProEduvate Portal.</li>
                        </ul>
                    </div>

                    <div style={{ display: 'flex', justifyContent: 'center', gap: '1rem', flexWrap: 'wrap' }}>
                        <Button variant="secondary" icon="refresh" onClick={handleReset}>
                            Submit Another Response
                        </Button>
                        <Link to="/">
                            <Button variant="primary" icon="home">
                                Return to Home
                            </Button>
                        </Link>
                    </div>
                </div>
            </div>
        );
    }

    return (
        <div className="onboard-page">
            <header className="onboard-header">
                <div className="onboard-header__badge">
                    <Icon name="userPlus" size={14} />
                    <span>Intern Onboarding Portal</span>
                </div>
                <h1 className="onboard-header__title">ProEduvate Internship Onboarding</h1>
                <p className="onboard-header__subtitle">
                    Please provide your contact, academic, and profile details to initiate your internship onboarding process.
                </p>
            </header>

            <div className="onboard-card">
                <div className="onboard-card__banner">
                    <div className="onboard-card__banner-icon">
                        <Icon name="fileText" size={20} />
                    </div>
                    <div className="onboard-card__banner-text">
                        <h4>Official Candidate Intake Form</h4>
                        <p>Your submission will be reviewed by admin to assign your Intern ID, mentor, and official tenure.</p>
                    </div>
                </div>

                <form onSubmit={handleSubmit} className="onboard-body" noValidate>
                    {formError && (
                        <div style={{ marginBottom: '1.5rem' }}>
                            <Alert variant="danger" icon="alertCircle" dismissible onDismiss={() => setFormError('')}>
                                {formError}
                            </Alert>
                        </div>
                    )}

                    {/* Section 1: Personal Details */}
                    <section className="onboard-section">
                        <div className="onboard-section__header">
                            <span className="onboard-section__num">1</span>
                            <h3 className="onboard-section__title">Personal Information</h3>
                        </div>

                        <div className="onboard-grid">
                            <Input
                                label="Full Name"
                                value={form.name}
                                onChange={set('name')}
                                error={errors.name}
                                placeholder="e.g. Aditi Sharma"
                                maxLength={100}
                                required
                            />

                            <Input
                                label="Email Address"
                                type="email"
                                value={form.email}
                                onChange={set('email')}
                                error={errors.email}
                                placeholder="aditi.sharma@example.com"
                                maxLength={100}
                                required
                            />

                            <Input
                                label="Mobile Number"
                                type="tel"
                                value={form.mobile}
                                onChange={set('mobile')}
                                error={errors.mobile}
                                placeholder="e.g. +91 98765 43210"
                                maxLength={50}
                                required
                            />

                            <Input
                                label="Date of Birth"
                                type="date"
                                value={form.dob}
                                onChange={set('dob')}
                                hint="Optional"
                            />
                        </div>
                    </section>

                    {/* Section 2: Academic Information */}
                    <section className="onboard-section">
                        <div className="onboard-section__header">
                            <span className="onboard-section__num">2</span>
                            <h3 className="onboard-section__title">Academic & Location Details</h3>
                        </div>

                        <div className="onboard-grid">
                            <div className="onboard-grid__full">
                                <Input
                                    label="Full College / University Name"
                                    value={form.college}
                                    onChange={set('college')}
                                    error={errors.college}
                                    placeholder="e.g. PSG College of Technology, Coimbatore"
                                    maxLength={200}
                                    required
                                />
                            </div>

                            <Input
                                label="Department / Branch"
                                value={form.department}
                                onChange={set('department')}
                                error={errors.department}
                                placeholder="e.g. Computer Science and Engineering"
                                maxLength={100}
                                required
                            />

                            <div>
                                <label className="year-selector-label">
                                    Current Year of Study <span style={{ color: 'var(--danger)' }}>*</span>
                                </label>
                                <div className="year-selector-grid">
                                    {[
                                        { val: '1', label: '1st Year', num: '1' },
                                        { val: '2', label: '2nd Year', num: '2' },
                                        { val: '3', label: '3rd Year', num: '3' },
                                        { val: '4', label: '4th Year', num: '4' },
                                    ].map((y) => (
                                        <button
                                            key={y.val}
                                            type="button"
                                            className={`year-pill-btn ${form.year === y.val ? 'is-active' : ''}`}
                                            onClick={() => handleYearSelect(y.val)}
                                        >
                                            <span>Year {y.num}</span>
                                            <small>{y.label}</small>
                                        </button>
                                    ))}
                                </div>
                                {errors.year && (
                                    <span style={{ display: 'block', color: 'var(--danger)', fontSize: '0.8rem', marginTop: '0.4rem' }}>
                                        {errors.year}
                                    </span>
                                )}
                            </div>

                            <div className="onboard-grid__full">
                                <Input
                                    label="Location / City"
                                    value={form.location}
                                    onChange={set('location')}
                                    placeholder="e.g. Bangalore, Karnataka"
                                    maxLength={100}
                                    hint="Your current city or hometown"
                                />
                            </div>
                        </div>
                    </section>

                    {/* Section 3: Professional Profiles */}
                    <section className="onboard-section">
                        <div className="onboard-section__header">
                            <span className="onboard-section__num">3</span>
                            <h3 className="onboard-section__title">Professional Profiles & Socials</h3>
                        </div>

                        <div className="onboard-grid">
                            <Input
                                label="LinkedIn Profile URL"
                                type="url"
                                value={form.linkedin}
                                onChange={set('linkedin')}
                                placeholder="https://linkedin.com/in/username"
                                maxLength={255}
                                hint="Helps us connect with your professional network"
                            />

                            <Input
                                label="GitHub Profile URL"
                                type="url"
                                value={form.github}
                                onChange={set('github')}
                                placeholder="https://github.com/username"
                                maxLength={255}
                                hint="Showcase your coding repositories and projects"
                            />
                        </div>
                    </section>

                    {/* Submit Button */}
                    <div className="onboard-actions">
                        <Button
                            type="submit"
                            variant="primary"
                            icon="send"
                            size="lg"
                            loading={submitting}
                        >
                            Submit Onboarding Application
                        </Button>
                    </div>
                </form>
            </div>
        </div>
    );
}
