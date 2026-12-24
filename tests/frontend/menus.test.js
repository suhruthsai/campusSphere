// Each role's menu: what is offered, and what must not be. (The server refuses the pages' data too; see tests/test_roles.py.)
import { describe, expect, it } from 'vitest';
import { getNavItems } from '../../src/components/layout/navConfig.js';

const paths = (role, roles) => getNavItems(role, roles).flatMap((i) => (i.dropdown ? i.items : [i])).map((i) => i.to);

describe('menus', () => {
  it('a visitor sees only public pages', () => {
    expect(paths(undefined).some((p) => p.startsWith('/admin'))).toBe(false);
    expect(paths(undefined).length).toBeLessThan(4);
  });
  it('students see no admin pages', () => {
    expect(paths('student', {}).filter((p) => p.startsWith('/admin'))).toEqual([]);
    expect(paths('student', {})).toContain('/services');
  });
  it('admins get user management', () => expect(paths('admin')).toContain('/admin/users'));
  it('a role the app does not know gets the visitor menu', () => expect(paths('principal!')).toEqual(paths(undefined)));
  it('no menu lists the same page twice', () => {
    for (const role of ['student', 'faculty', 'staff', 'admin']) {
      const p = paths(role, {});
      expect(new Set(p).size, `${role}: ${p}`).toBe(p.length);
    }
  });
});
