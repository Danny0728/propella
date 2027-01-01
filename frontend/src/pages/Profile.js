import React, { useState, useEffect } from 'react';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';
import api, { errorMessage } from '../utils/api';
import { Camera, Save, Key } from 'lucide-react';
import ImageCropper from '../components/ImageCropper';

const EMPTY_PASSWORDS = { current_password: '', new_password: '', confirm: '' };

export default function Profile() {
  const { user, updateUser } = useAuth();
  const toast = useToast();
  const [form, setForm] = useState({ full_name: '', phone: '' });
  const [pwForm, setPwForm] = useState(EMPTY_PASSWORDS);
  const [saving, setSaving] = useState(false);
  const [cropSrc, setCropSrc] = useState(null);
  const mustChange = user?.must_change_password;

  useEffect(() => {
    setForm({ full_name: user?.full_name || '', phone: user?.phone || '' });
  }, [user?.full_name, user?.phone]);

  const save = async () => {
    setSaving(true);
    try {
      await api.put('/api/auth/profile', form);
      updateUser(form);
      toast.success('Profile updated');
    } catch (err) { toast.error(errorMessage(err, 'Error saving profile')); }
    finally { setSaving(false); }
  };

  const changePassword = async () => {
    const { current_password, new_password, confirm } = pwForm;
    if (new_password !== confirm) { toast.error('Passwords do not match'); return; }
    if (new_password.length < 8) { toast.error('Password must be at least 8 characters'); return; }
    try {
      const res = await api.put('/api/auth/profile/password', { current_password, new_password });
      // Changing the password ends every older session, including this token
      localStorage.setItem('token', res.data.token);
      setPwForm(EMPTY_PASSWORDS);
      updateUser({ must_change_password: false });
      toast.success('Password changed');
    } catch (err) { toast.error(errorMessage(err, 'Error changing password')); }
  };

  const choosePicture = (e) => {
    const file = e.target.files[0];
    e.target.value = '';
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (ev) => setCropSrc(ev.target.result);
    reader.readAsDataURL(file);
  };

  const handleCropped = async (blob) => {
    setCropSrc(null);
    const formData = new FormData();
    formData.append('file', blob, 'profile.jpg');
    try {
      const res = await api.post('/api/auth/profile/picture', formData, { headers: { 'Content-Type': 'multipart/form-data' } });
      updateUser({ profile_picture: res.data.profile_picture });
      toast.success('Profile picture updated');
    } catch (err) { toast.error(errorMessage(err, 'Error uploading picture')); }
  };

  return (
    <div className="space-y-6 max-w-2xl">
      {cropSrc && <ImageCropper src={cropSrc} shape="circle" onCrop={handleCropped} onCancel={() => setCropSrc(null)} />}
      <div>
        <h3 className="text-xl font-bold text-white">My Profile</h3>
        <p className="text-dark-400 text-sm">Manage your account details and password</p>
      </div>

      {mustChange && (
        <div className="p-3 rounded-lg text-sm bg-orange-500/10 text-orange-400">
          You are using a temporary password. Choose your own below to continue.
        </div>
      )}

      {!mustChange && <>
      {/* Profile Picture */}
      <div className="glass rounded-xl p-5">
        <h4 className="text-white font-medium mb-4">Profile Picture</h4>
        <div className="flex items-center gap-4">
          <div className="relative">
            <div className="w-20 h-20 rounded-full bg-primary-500/20 flex items-center justify-center overflow-hidden border-2 border-dark-600">
              {user?.profile_picture ? (
                <img src={user.profile_picture} alt="Profile" className="w-full h-full object-cover" />
              ) : (
                <span className="text-2xl font-bold text-primary-400">{user?.full_name?.charAt(0)}</span>
              )}
            </div>
          </div>
          <div>
            <input type="file" accept="image/jpeg,image/png" id="pic-upload" className="hidden" onChange={choosePicture} />
            <label htmlFor="pic-upload" className="cursor-pointer flex items-center gap-2 px-4 py-2 bg-blue-500/10 text-blue-400 hover:bg-blue-500/20 rounded-lg text-sm border border-blue-500/20">
              <Camera className="w-4 h-4" /> Upload Photo
            </label>
            <p className="text-dark-500 text-xs mt-1">JPG, PNG supported</p>
          </div>
        </div>
      </div>

      {/* Profile Details */}
      <div className="glass rounded-xl p-5 space-y-4">
        <h4 className="text-white font-medium">Account Details</h4>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {[['Name','full_name'],['Phone','phone']].map(([label, key]) => (
            <div key={key}>
              <label className="block text-sm text-dark-300 mb-1">{label}</label>
              <input value={form[key]} onChange={e => setForm({...form, [key]: e.target.value})}
                className="w-full px-3 py-2 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm focus:outline-none focus:border-primary-500" />
            </div>
          ))}
          <div>
            <label className="block text-sm text-dark-300 mb-1">Email</label>
            <p className="px-3 py-2 text-dark-400 text-sm">{user?.email}</p>
          </div>
        </div>
        <button onClick={save} disabled={saving} className="flex items-center gap-2 px-6 py-2 bg-primary-500 hover:bg-primary-600 text-dark-900 font-medium rounded-lg text-sm">
          <Save className="w-4 h-4" />{saving ? 'Saving...' : 'Save Changes'}
        </button>
      </div>

      </>}

      {/* Change Password */}
      <div className="glass rounded-xl p-5 space-y-4">
        <h4 className="text-white font-medium flex items-center gap-2"><Key className="w-4 h-4" />Change Password</h4>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {[['Current Password', 'current_password'], ['New Password', 'new_password'], ['Confirm New Password', 'confirm']].map(([label, key]) => (
            <div key={key}>
              <label htmlFor={key} className="block text-sm text-dark-300 mb-1">{label}</label>
              <input id={key} type="password" value={pwForm[key]} onChange={e => setPwForm({...pwForm, [key]: e.target.value})}
                className="w-full px-3 py-2 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm focus:outline-none focus:border-primary-500" />
            </div>
          ))}
        </div>
        <button onClick={changePassword} className="flex items-center gap-2 px-6 py-2 bg-orange-500/10 text-orange-400 hover:bg-orange-500/20 border border-orange-500/20 rounded-lg text-sm">
          <Key className="w-4 h-4" />Change Password
        </button>
      </div>
    </div>
  );
}
