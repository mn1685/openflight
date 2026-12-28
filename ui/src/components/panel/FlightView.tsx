import { useRef } from 'react';
import { useUnitPreference } from '../../state/useUnitPreference';
import type { Shot } from '../../types/shot';
import { formatDistance, formatSpeed, getDistanceUnit, getSpeedUnit } from '../../utils/units';
import { PanelAction } from './PanelAction';
import './flight.css';

type XYZ = [number, number, number];

function Trace({ points, label, top = false }: { points: XYZ[]; label: string; top?: boolean }) {
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => (top ? p[1] : -p[2]));
  const left = Math.min(...xs, 0);
  const min = Math.min(0, ...ys);
  const dx = Math.max(0.01, Math.max(...xs, 0) - left);
  const dy = Math.max(dx / 4, Math.max(...ys, 0) - min);
  const x = (v: number) => 12 + (296 * (v - left)) / dx;
  const y = (v: number) => 50 + (74 * (v - (min + Math.max(...ys, 0)) / 2)) / dy;
  const path = xs.map((v, i) => [x(v), y(ys[i])]);
  const end = path[path.length - 1];
  return (
    <figure>
      <figcaption>{label}</figcaption>
      <svg viewBox="0 0 320 100" role="img" aria-label={label}>
        <path d={`M12 ${y(0)}H308 M${x(0)} 8V92`} stroke="#739391" strokeDasharray="4 4" />
        <polyline points={path.map((p) => p.join(',')).join(' ')} fill="none" stroke="#69e5c2" strokeWidth="2.2" />
        <circle cx={path[0][0]} cy={path[0][1]} r="3" fill="white" />
        <circle cx={end[0]} cy={end[1]} r="4" fill="#ffd665" />
      </svg>
    </figure>
  );
}

export function FlightView({ shot }: { shot: Shot }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const { unitSystem } = useUnitPreference();
  const report = shot.outdoor;
  const club = shot.club_trace;
  if (!report?.xyz_yd.length) return null;
  const points = report.xyz_yd;
  const [carry, side] = points[points.length - 1];
  const distance = (v: number) => formatDistance(v, unitSystem, 1) + ' ' + getDistanceUnit(unitSystem);
  const lateral = (v: number) => distance(Math.abs(v)) + (v > 0 ? ' right' : v < 0 ? ' left' : '');
  const site = report.site;
  const trace = club?.samples.map(([, x, y, z]): XYZ => [x, y, z]);
  return (
    <>
      <PanelAction variant="secondary" onClick={() => dialog.current?.showModal()}>
        Flight
      </PanelAction>
      <dialog className="of-flight" ref={dialog} aria-label="Flight prediction">
        <div className="of-flight-head">
          <strong>{shot.club} · Predicted landing</strong>
          <PanelAction onClick={() => dialog.current?.close()}>Close</PanelAction>
        </div>
        <section>
          <h2>
            {distance(carry)} forward · {lateral(side)}
          </h2>
          <p>
            Apex {distance(report.apex_yd)} · {report.time_s.toFixed(2)} s aloft
          </p>
          <div className="of-flight-grid">
            <Trace points={points} label="Side view · Height" />
            <Trace points={points} top label="Top view · Right is down" />
          </div>
          <p>
            Landing speed {formatSpeed(report.landing_mph, unitSystem)} {getSpeedUnit(unitSystem)} · Descent{' '}
            {report.descent_deg.toFixed(1)}°
          </p>
          <h3>Model inputs</h3>
          <p>
            {Math.round(report.launch.spin_rpm)} rpm ({report.launch.spin_source.replaceAll('_', ' ')}) · Axis{' '}
            {report.launch.spin_axis_deg.toFixed(1)}° ({report.axis_source})
          </p>
          <p>
            Launch {report.launch.launch_angle_v.toFixed(1)}° up ({report.vertical_source}) ·{' '}
            {report.launch.launch_angle_h.toFixed(1)}° horizontal ({report.horizontal_source.replaceAll('_', ' ')})
          </p>
          <p>
            {site
              ? `Tailwind ${site.tail_mph} mph · Rightward wind ${site.right_mph} mph · Grade ${site.grade_pct}% · ${site.temperature_c} °C · ${site.pressure_hpa} hPa · ${site.humidity_pct}% RH`
              : 'Assumes calm air, standard density and level ground.'}
          </p>
          <h3>How spin tilt affects landing</h3>
          {report.axis_minus_plus_5_yards.map((point, i) => (
            <p key={i}>
              {i ? '+5°' : '−5°'} ·{' '}
              {point ? `${distance(point[0])} forward · ${lateral(point[1])}` : 'Landing unresolved'}
            </p>
          ))}
          <details>
            <summary>Other landing sensitivities</summary>
            {Object.entries(report.sensitivity_yd ?? {}).map(([label, results]) => (
              <div key={label}>
                <strong>{label}</strong>
                {results.map((point, i) => (
                  <p key={i}>
                    {i ? 'Higher' : 'Lower'} ·{' '}
                    {point ? `${distance(point[0])} forward · ${lateral(point[1])}` : 'Landing unresolved'}
                  </p>
                ))}
              </div>
            ))}
          </details>
          <small>Each scenario changes one input. Actual landing may fall outside these examples.</small>
          <h3>Clubhead near impact</h3>
          {club && trace?.length ? (
            <>
              <p>
                {club.source} · Path {club.path_deg.toFixed(1)}° · Attack {club.attack_deg.toFixed(1)}°
              </p>
              <div className="of-flight-grid">
                <Trace points={trace} label="Club height" />
                <Trace points={trace} top label="Club path · Right is down" />
              </div>
              <small>
                Estimated position relative to contact. Scores reflect signal support. Post-impact depth is
                extrapolated.
              </small>
              <table>
                <thead>
                  <tr>
                    {['ms', 'Fwd mm', 'Right mm', 'Up mm', 'Score'].map((v) => (
                      <th key={v}>{v}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {club.samples.map(([t, x, y, z, q]) => (
                    <tr key={t}>
                      <td>{t.toFixed(1)}</td>
                      <td>{x.toFixed(1)}</td>
                      <td>{y.toFixed(1)}</td>
                      <td>{z.toFixed(1)}</td>
                      <td>{q.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : (
            <p>Insufficient evidence for a 3D club trace.</p>
          )}
        </section>
      </dialog>
    </>
  );
}
