import React, { useEffect, useState } from 'react';
import api from '../utils/api';

// Picks one unit type from the property inventory. onChange gets the unit, or null when cleared.
export default function UnitSelect({ value, onChange, required = false, emptyLabel = 'Select Property' }) {
  const [tree, setTree] = useState([]);
  const [state, setState] = useState('loading');

  useEffect(() => {
    api.get('/api/v2/property-tree')
      .then((res) => { setTree(res.data.tree); setState('ready'); })
      .catch(() => setState('failed'));
  }, []);

  const projects = tree.flatMap((dev) => dev.projects.map((p) => ({ ...p, label: `${dev.name} - ${p.name}` })))
    .filter((p) => p.unit_types.length > 0);
  const units = projects.flatMap((p) => p.unit_types);
  const placeholder = {
    loading: 'Loading properties…',
    failed: 'Could not load properties',
    ready: units.length ? emptyLabel : 'No properties added yet',
  }[state];

  return (
    <select
      value={value || ''}
      required={required}
      onChange={(e) => onChange(units.find((u) => u.id === e.target.value) || null)}
      className="w-full px-3 py-2 bg-dark-800 border border-dark-600 rounded-lg text-white text-sm"
    >
      <option value="">{placeholder}</option>
      {state === 'ready' && value && !units.some((u) => u.id === value) && <option value={value}>No longer available</option>}
      {projects.map((p) => (
        <optgroup key={p.id} label={p.label}>
          {p.unit_types.map((u) => (
            <option key={u.id} value={u.id}>
              {u.bedroom} {u.unit_type}{u.area_sqft ? ` (${u.area_sqft} sqft)` : ''}{u.price_usd ? ` - $${u.price_usd.toLocaleString()}` : ''}
            </option>
          ))}
        </optgroup>
      ))}
    </select>
  );
}
