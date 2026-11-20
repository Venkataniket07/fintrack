import { Dialog } from '@angular/cdk/dialog';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { vi } from 'vitest';
import { Party } from '../../models/party';
import { PartiesService } from '../../parties.service';
import { formatInr } from '../../shared/inr';
import { Snackbar } from '../../shared/snackbar';
import { buttonIn, choose, flat, tick, type } from '../../testing/dialog-helpers';
import { party } from '../../testing/party-fixture';
import { People } from './people';
import { ImportLauncher } from '../../shared/open-import';

const INITIALS = {
  score: 50,
  reasons: [{ points: 50, text: 'One name has an initial where the other has the whole word' }],
};
const SAME = {
  score: 70,
  reasons: [{ points: 70, text: 'The names are the same once case, spaces and titles are ignored' }],
};

describe('People page', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<People>;

  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    await TestBed.configureTestingModule({
      imports: [People],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(People);
    fixture.detectChanges();
  });

  afterEach(() => {
    TestBed.inject(Dialog).closeAll();
    // The offers are read beside the list; the tests about the list leave them unanswered.
    for (const url of ['/api/parties/same-business', '/api/parties/similar-names']) {
      http.match(url).forEach((r) => r.flush({ items: [] }));
    }
    http
      .match({ method: 'GET', url: '/api/parties/offers/checked' })
      .forEach((r) => r.flush({ last_checked: null }));
    http.match({ method: 'GET', url: '/api/people/recent' }).forEach((r) => r.flush({ items: [] }));
    http.verify();
    vi.useRealTimers();
  });

  const root = () => fixture.nativeElement as HTMLElement;
  const text = () => flat(root());
  // The page shows one card at a time, like Transfers; the cards are looked up on their own chip.
  function inTab(label: string) {
    const chip = [...root().querySelectorAll<HTMLButtonElement>('.chips .chip')].find((c) =>
      flat(c).startsWith(label),
    );
    if (chip && chip.getAttribute('aria-pressed') !== 'true') {
      chip.click();
      fixture.detectChanges();
    }
  }
  const peopleCard = () => {
    inTab('People');
    return root().querySelector<HTMLElement>('section.people');
  };
  const payeesCard = () => {
    inTab('Payees');
    return root().querySelector<HTMLElement>('section.payees');
  };
  const rowsIn = (card: HTMLElement | null) => [...(card?.querySelectorAll('tbody tr') ?? [])];
  const names = (card: HTMLElement | null) =>
    rowsIn(card).map((r) => r.querySelector('th')?.textContent?.trim());
  const people = () => names(peopleCard());
  const payees = () => names(payeesCard());

  function show(items: Party[]) {
    http.expectOne('/api/parties').flush({ items });
    fixture.detectChanges();
  }

  const me = () => party({ id: 9, kind: 'self', name: 'Self' });
  const shop = () =>
    party({ id: 1, name: 'Test Shop', count: 4, debit_paise: 123450, credit_paise: 0, aliases: 3 });
  const bank = () =>
    party({ id: 4, kind: 'institution', name: 'Test Bank', count: 1, debit_paise: 500 });
  const amy = () =>
    party({
      id: 2,
      kind: 'person',
      name: 'Amy Test',
      count: 2,
      debit_paise: 1000,
      credit_paise: 250000,
      aliases: 1,
    });
  const bob = () => party({ id: 3, kind: 'person', name: 'Bob Test' });

  const rowOf = (name: string) => {
    for (const label of ['People', 'Payees']) {
      inTab(label);
      const found = [...root().querySelectorAll('tbody tr')].find(
        (r) => r.querySelector('th')?.textContent?.trim() === name,
      );
      if (found) return found;
    }
    return undefined as never;
  };
  const cells = (name: string) => [...rowOf(name).children].map((c) => flat(c));
  const dialog = (tag: string) => document.querySelector(tag) as HTMLElement | null;

  // A row opens one popup with what can be done to it; its buttons open the rest.
  function openRow(name: string) {
    buttonIn(rowOf(name), name)!.click();
    tick();
    fixture.detectChanges();
  }

  function open(name: string, label: 'Rename' | 'Merge into another') {
    openRow(name);
    buttonIn(dialog('app-party-popup')!, label)!.click();
    tick();
    fixture.detectChanges();
  }

  describe('states', () => {
    it('says it is loading while the request is out', () => {
      expect(root().querySelector('[role="status"]')?.textContent).toContain('Loading people');
      http.expectOne('/api/parties').flush({ items: [] });
    });

    it('says what to do when there is nobody, and does not count you', () => {
      show([me()]);
      expect(text()).toContain('No people or payees yet');
      const opens = vi.spyOn(TestBed.inject(ImportLauncher), 'open').mockResolvedValue();
      [...root().querySelectorAll('button')]
        .find((b) => b.textContent?.trim() === 'Import a statement')!
        .click();
      expect(opens).toHaveBeenCalled();
      expect(root().querySelector('table')).toBeNull();
    });

    it('shows a plain error with a working retry', () => {
      http.expectOne('/api/parties').flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(root().querySelector('[role="alert"]')?.textContent).toContain(
        'Could not load people',
      );
      buttonIn(root(), 'Retry')!.click();
      show([amy()]);
      expect(root().querySelector('[role="alert"]')).toBeNull();
      expect(people()).toEqual(['Amy Test']);
    });
  });

  describe('the page', () => {
    it('is titled People & payees, with chips like Transfers: People, Payees, May be one and Recent links', () => {
      show([me(), amy(), bob(), shop(), bank()]);
      expect(flat(root().querySelector('h1'))).toBe('People & payees');
      const chips = [...root().querySelectorAll('.chips .chip')];
      expect(chips.map((c) => flat(c))).toEqual(['People', 'Payees', 'May be one', 'Recent links']);
      expect(chips.map((c) => c.getAttribute('aria-pressed'))).toEqual([
        'true',
        'false',
        'false',
        'false',
      ]);
    });

    it('opens on the people and shows one card at a time', () => {
      show([me(), amy(), bob(), shop(), bank()]);
      expect([...root().querySelectorAll('h2')].map((h) => flat(h))).toEqual(['People']);
      expect(people()).toEqual(['Amy Test', 'Bob Test']);
      inTab('Payees');
      expect([...root().querySelectorAll('h2')].map((h) => flat(h))).toEqual(['Payees']);
      expect(payees()).toEqual(['Test Shop', 'Test Bank']);
      expect(root().querySelector('section.people')).toBeNull();
    });

    it('opens on the tab a link names', async () => {
      await TestBed.inject(Router).navigateByUrl('/?tab=payees');
      const second = TestBed.createComponent(People);
      second.detectChanges();
      http.match(() => true).forEach((r) => {
        const url = r.request.url;
        r.flush(
          url === '/api/parties'
            ? { items: [amy()] }
            : url.endsWith('/checked')
              ? { last_checked: null }
              : { items: [] },
        );
      });
      second.detectChanges();
      const on = second.nativeElement.querySelector('.chips .chip[aria-pressed="true"]');
      expect(flat(on)).toBe('Payees');
    });

    it('names the Find matches button the same whether or not its label shows, and gives it an icon for a phone', () => {
      show([amy()]);
      const find = buttonIn(root(), 'Find matches')!;
      expect(find.getAttribute('aria-label')).toBe('Find matches');
      expect(find.querySelector('app-icon')).not.toBeNull();
      expect(find.querySelector('.lbl')).not.toBeNull();
    });

    it('lists the offers in a card of their own, under the May be one chip with its count', () => {
      http.expectOne('/api/parties').flush({ items: [amy()] });
      http.expectOne('/api/parties/same-business').flush({ items: [] });
      http
        .expectOne('/api/parties/similar-names')
        .flush({
          items: [
            {
              level: 2,
              source: party({ id: 20, kind: 'person', name: 'R Kumar' }),
              target: party({ id: 21, kind: 'person', name: 'Ravi Kumar' }),
              ...INITIALS,
            },
          ],
        });
      fixture.detectChanges();
      expect(root().querySelector('section.offers')).toBeNull();
      inTab('May be one');
      expect(root().querySelector('section.offers ul.offer-list > li.offer')).not.toBeNull();
      expect(root().querySelector('.chips .chip .cnt')?.textContent?.trim()).toBe('1');
    });

    it('has the info icon beside the title and no paragraph under it', () => {
      show([amy()]);
      expect(root().querySelector('.lede')).toBeNull();
      const icon = root().querySelector<HTMLButtonElement>('.ttl app-info button')!;
      expect(icon.getAttribute('aria-label')).toBe('About People & payees');
      icon.click();
      tick();
      expect(flat(document.querySelector('app-info-dialog'))).toContain(
        'Totals here include transfers and investments',
      );
    });

    describe('Last checked', () => {
      const stamp = () => flat(root().querySelector('.head-tools .faint'));

      it('says nothing before Find matches has been pressed', () => {
        show([amy()]);
        http.expectOne('/api/parties/offers/checked').flush({ last_checked: null });
        fixture.detectChanges();
        expect(root().querySelector('.head-tools .faint')).toBeNull();
      });

      it('says when it was last pressed, beside the buttons', () => {
        show([amy()]);
        http
          .expectOne('/api/parties/offers/checked')
          .flush({ last_checked: '2026-10-26T09:00:00+00:00' });
        fixture.detectChanges();
        expect(stamp()).toMatch(/^Last checked 26 Oct( 2026)?$/);
      });

      it('moves forward when Find matches finds something, and when it finds nothing', () => {
        show([amy()]);
        http.expectOne('/api/parties/offers/checked').flush({ last_checked: null });
        http.expectOne('/api/parties/same-business').flush({ items: [] });
        http.expectOne('/api/parties/similar-names').flush({ items: [] });
        buttonIn(root(), 'Find matches')!.click();
        http.expectOne('/api/parties/same-business').flush({ items: [] });
        http.expectOne('/api/parties/similar-names').flush({ items: [] });
        http
          .expectOne({ method: 'POST', url: '/api/parties/offers/checked' })
          .flush({ last_checked: '2026-10-27T09:00:00+00:00' });
        tick();
        fixture.detectChanges();
        expect(stamp()).toMatch(/^Last checked 27 Oct( 2026)?$/);
      });

      it('does not move when the offers could not be read', () => {
        show([amy()]);
        http.expectOne('/api/parties/offers/checked').flush({ last_checked: null });
        http.expectOne('/api/parties/same-business').flush({ items: [] });
        http.expectOne('/api/parties/similar-names').flush({ items: [] });
        buttonIn(root(), 'Find matches')!.click();
        http
          .expectOne('/api/parties/same-business')
          .flush('down', { status: 500, statusText: 'Server Error' });
        http.expectOne('/api/parties/similar-names').flush({ items: [] });
        tick();
        fixture.detectChanges();
        expect(root().querySelector('.head-tools .faint')).toBeNull();
      });
    });

    describe('Find matches', () => {
      const pair = () => ({
        level: 2,
        source: party({ id: 20, kind: 'person', name: 'R Kumar' }),
        target: party({ id: 21, kind: 'person', name: 'Ravi Kumar' }),
        ...INITIALS,
      });

      function find(same: unknown[], names: unknown[]) {
        show([amy()]);
        http.expectOne('/api/parties/same-business').flush({ items: [] });
        http.expectOne('/api/parties/similar-names').flush({ items: [] });
        buttonIn(root(), 'Find matches')!.click();
        fixture.detectChanges();
        expect(buttonIn(root(), 'Looking…')!.disabled).toBe(true);
        http.expectOne('/api/parties/same-business').flush({ items: same });
        http.expectOne('/api/parties/similar-names').flush({ items: names });
        http
          .expectOne({ method: 'POST', url: '/api/parties/offers/checked' })
          .flush({ last_checked: '2026-10-27T09:00:00+00:00' });
        tick();
        fixture.detectChanges();
        return flat(document.querySelector('app-result-dialog'));
      }

      it('reads the offers again and says how many pairs may be one', () => {
        expect(find([], [pair()])).toContain('Found 1 pair that may be one');
        expect(buttonIn(root(), 'Find matches')!.disabled).toBe(false);
        expect(root().querySelector('.chips .chip .cnt')?.textContent?.trim()).toBe('1');
      });

      it('says so when no pair is found', () => {
        expect(find([], [])).toContain('No pairs that may be one');
      });

      it('says so when the offers cannot be read', () => {
        show([amy()]);
        http.expectOne('/api/parties/same-business').flush({ items: [] });
        http.expectOne('/api/parties/similar-names').flush({ items: [] });
        buttonIn(root(), 'Find matches')!.click();
        http
          .expectOne('/api/parties/same-business')
          .flush('down', { status: 500, statusText: 'Server Error' });
        http.expectOne('/api/parties/similar-names').flush({ items: [] });
        tick();
        expect(flat(document.querySelector('app-result-dialog'))).toContain(
          'Could not look for matches',
        );
      });
    });

    it('has an Add person button that opens the form, and gives focus back when it closes', () => {
      show([amy()]);
      const add = buttonIn(root(), 'Add person')!;
      document.body.appendChild(root());
      add.focus();
      add.click();
      tick();
      expect(dialog('app-add-person')).not.toBeNull();
      buttonIn(dialog('app-add-person')!, 'Cancel')!.click();
      tick();
      expect(dialog('app-add-person')).toBeNull();
      expect(document.activeElement).toBe(add);
      root().remove();
    });

    it('opens Add person on its name box, not on the Close button', () => {
      show([amy()]);
      document.body.appendChild(root());
      buttonIn(root(), 'Add person')!.click();
      tick();
      expect(document.activeElement?.id).toBe('new-person-name');
      root().remove();
    });

    it('offers Add person even when there is nobody yet', () => {
      show([me()]);
      expect(buttonIn(root(), 'Add person')).toBeDefined();
    });
  });

  describe('what was spent', () => {
    const tone = (el: Element | null | undefined) => el?.querySelector('app-money')?.getAttribute('data-tone');

    it('shows Paid to and Spent in the expense colour, as the Transactions page shows a spend', () => {
      show([me(), amy(), shop()]);
      expect(tone(rowOf('Amy Test').querySelector('td.num'))).toBe('expense');
      expect(tone(rowOf('Test Shop').querySelectorAll('td.num')[0])).toBe('expense');
    });

    it('leaves a zero in the plain colour and shows received in the income colour', () => {
      show([party({ id: 1, name: 'Test Employer', credit_paise: 920000 })]);
      const cells = rowOf('Test Employer').querySelectorAll('td.num');
      expect(cells[0].querySelector('app-money')).toBeNull();
      expect(tone(cells[1])).toBe('income');
    });
  });

  describe('Link rows on a payee', () => {
    it('has a Link rows button on each payee row, named for the payee', () => {
      show([me(), amy(), shop(), bank()]);
      const buttons = [...payeesCard()!.querySelectorAll('tbody button.link-rows')];
      expect(buttons.map((b) => b.getAttribute('aria-label'))).toEqual([
        'Link rows of Test Shop',
        'Link rows of Test Bank',
      ]);
      expect(buttons.map((b) => flat(b))).toEqual(['Link rows', 'Link rows']);
    });

    it('opens the link popup for that payee, asking for its rows, and gives focus back on closing', () => {
      show([me(), amy(), shop()]);
      document.body.appendChild(root());
      const open = payeesCard()!.querySelector<HTMLButtonElement>('button.link-rows')!;
      open.focus();
      open.click();
      tick();
      http.expectOne('/api/people/link-rows?payee=1').flush({ items: [] });
      tick();
      expect(dialog('app-add-person')).not.toBeNull();
      expect(
        flat(dialog('app-add-person')!.closest('[role="dialog"]')!.querySelector('#dialog-frame-title')),
      ).toBe('Link “Test Shop” to a person');
      buttonIn(dialog('app-add-person')!, 'Cancel')!.click();
      tick();
      expect(document.activeElement).toBe(open);
      root().remove();
    });
  });

  describe('Recent links', () => {
    const link = (over: object = {}) => ({
      kind: 'link',
      id: 7,
      at: '2026-10-22T09:00:00+00:00',
      name: 'Sunita Iyer',
      source: null,
      payees: ['S Iyer'],
      rows: 12,
      upi_ids: 1,
      names: 0,
      ...over,
    });
    const merged = (over: object = {}) => ({
      kind: 'merge',
      id: 4,
      at: '2026-10-18T09:00:00+00:00',
      name: 'Meena Krishnan',
      source: 'Meena K',
      payees: [],
      rows: 21,
      upi_ids: 0,
      names: 3,
      ...over,
    });
    const card = () => {
      inTab('Recent links');
      return root().querySelector<HTMLElement>('section.recent');
    };
    const lines = () =>
      [...(card()?.querySelectorAll('li.entry') ?? [])].map((e) => ({
        title: flat(e.querySelector('.rt')),
        sub: flat(e.querySelector('.rs')),
      }));

    function showRecent(items: unknown[]) {
      show([amy()]);
      http.expectOne('/api/parties/same-business').flush({ items: [] });
      http.expectOne('/api/parties/similar-names').flush({ items: [] });
      http.expectOne('/api/people/recent').flush({ items });
      fixture.detectChanges();
    }

    it('says it is loading, not that there is nothing to undo, until the list arrives', () => {
      show([amy()]);
      expect(flat(card())).toContain('Loading');
      expect(flat(card())).not.toContain('Nothing to undo');
      http.expectOne('/api/people/recent').flush({ items: [] });
      fixture.detectChanges();
      expect(flat(card())).toContain('Nothing to undo');
      expect(flat(card())).not.toContain('Loading');
    });

    it('says the list could not be read, with a Retry, instead of saying there is nothing to undo', () => {
      show([amy()]);
      http.expectOne('/api/people/recent').flush('down', { status: 500, statusText: 'Server Error' });
      fixture.detectChanges();
      expect(flat(card())).toContain('Could not load the recent links');
      expect(flat(card())).not.toContain('Nothing to undo');
      buttonIn(card()!, 'Retry')!.click();
      http.expectOne('/api/people/recent').flush({ items: [link()] });
      fixture.detectChanges();
      expect(lines().length).toBe(1);
      expect(flat(card())).not.toContain('Could not load');
    });

    it('says there is nothing to undo when nothing was linked or merged', () => {
      showRecent([]);
      expect(lines()).toEqual([]);
      expect(flat(card())).toContain('Nothing to undo');
    });

    it('counts the entries after its chip', () => {
      showRecent([link(), merged()]);
      const chip = [...root().querySelectorAll('.chips .chip')].find((c) =>
        flat(c).startsWith('Recent links'),
      );
      expect(flat(chip)).toBe('Recent links · 2');
    });

    it('lists a link with its payee, person, date and rows', () => {
      showRecent([link()]);
      expect(flat(card()!.querySelector('h2'))).toBe('Recent links · can be undone');
      expect(lines()).toEqual([
        {
          title: 'Payee “S Iyer” linked to Sunita Iyer',
          sub: expect.stringMatching(/^You confirmed on 22 Oct( 2026)? · 12 rows got the person$/),
        },
      ]);
    });

    it('names a few payees together, and says UPI IDs when the link gave no rows', () => {
      showRecent([
        link({ payees: ['A Rao', 'B Rao'] }),
        link({ id: 8, payees: ['A', 'B', 'C'] }),
        link({ id: 9, payees: [], rows: 0, upi_ids: 2 }),
      ]);
      expect(lines().map((l) => l.title)).toEqual([
        'Payees “A Rao” and “B Rao” linked to Sunita Iyer',
        'Payees “A”, “B” and “C” linked to Sunita Iyer',
        '2 UPI IDs linked to Sunita Iyer',
      ]);
      expect(lines()[2].sub).toMatch(/^You confirmed on 22 Oct( 2026)?$/);
    });

    it('lists a merge with the names and rows that moved', () => {
      showRecent([merged()]);
      expect(lines()).toEqual([
        {
          title: '“Meena K” merged into Meena Krishnan',
          sub: expect.stringMatching(/^You confirmed on 18 Oct( 2026)? · 3 names, 21 rows moved$/),
        },
      ]);
    });

    it('shows five and offers the rest', () => {
      showRecent(Array.from({ length: 8 }, (_, i) => link({ id: i + 1 })));
      expect(lines().length).toBe(5);
      buttonIn(card()!, 'Show 3 more')!.click();
      fixture.detectChanges();
      expect(lines().length).toBe(8);
    });

    it('undoes a link, says how many rows went back, and reads the list again', () => {
      showRecent([link()]);
      buttonIn(card()!, 'Undo link')!.click();
      const req = http.expectOne({ method: 'POST', url: '/api/people/links/7/undo' });
      req.flush({ restored: 12, kept: 0, owners_removed: 1 });
      http.expectOne('/api/parties').flush({ items: [amy()] });
      http.expectOne('/api/people/recent').flush({ items: [] });
      fixture.detectChanges();
      expect(TestBed.inject(Snackbar).current()?.text).toBe('Link undone. 12 rows went back.');
      expect(lines()).toEqual([]);
    });

    it('says how many rows stayed when some changed since the link', () => {
      showRecent([link()]);
      buttonIn(card()!, 'Undo link')!.click();
      http
        .expectOne({ method: 'POST', url: '/api/people/links/7/undo' })
        .flush({ restored: 10, kept: 2, owners_removed: 1 });
      http.expectOne('/api/parties').flush({ items: [amy()] });
      http.expectOne('/api/people/recent').flush({ items: [] });
      expect(TestBed.inject(Snackbar).current()?.text).toBe(
        'Link undone. 10 rows went back; 2 changed since and were left.',
      );
    });

    it('undoes a merge and reads the lists again', () => {
      showRecent([merged()]);
      buttonIn(card()!, 'Undo merge')!.click();
      http
        .expectOne({ method: 'POST', url: '/api/parties/merges/4/undo' })
        .flush({ source_id: 5, restored: 24, kept: [] });
      http.expectOne('/api/parties').flush({ items: [amy()] });
      http.expectOne('/api/parties/same-business').flush({ items: [] });
      http.expectOne('/api/parties/similar-names').flush({ items: [] });
      http.expectOne('/api/people/recent').flush({ items: [] });
      fixture.detectChanges();
      expect(TestBed.inject(Snackbar).current()?.text).toBe('Merge undone. “Meena K” is back.');
      expect(lines()).toEqual([]);
    });

    it('keeps the entry and says why when the server refuses', () => {
      showRecent([merged()]);
      buttonIn(card()!, 'Undo merge')!.click();
      http
        .expectOne({ method: 'POST', url: '/api/parties/merges/4/undo' })
        .flush(
          { detail: { code: 'later_merge', message: 'Undo the later merge first.' } },
          { status: 409, statusText: 'Conflict' },
        );
      fixture.detectChanges();
      expect(TestBed.inject(Snackbar).current()?.text).toBe('Undo the later merge first.');
      expect(lines().length).toBe(1);
    });
  });

  describe('People card', () => {
    it('shows each person with what was paid to and received from them and the rows, and no payee', () => {
      show([me(), amy(), shop()]);
      expect(people()).toEqual(['Amy Test']);
      expect([...peopleCard()!.querySelectorAll('thead th')].map((h) => flat(h))).toEqual([
        'Name',
        'Paid to',
        'Received',
        'Rows',
      ]);
      expect(cells('Amy Test')).toEqual([
        'Amy Test',
        formatInr(1000),
        formatInr(250000, { signed: true }),
        '2',
      ]);
    });

    it('says the totals include transfers and investments', () => {
      show([amy()]);
      expect(flat(peopleCard()!.querySelector('.meta'))).toBe(
        'Totals include transfers and investments',
      );
    });

    it('shows nothing paid or received as ₹0.00', () => {
      show([bob()]);
      expect(cells('Bob Test')).toEqual(['Bob Test', formatInr(0), formatInr(0), '0']);
    });

    it('colours what was received green, with its plus sign', () => {
      show([amy()]);
      expect(rowOf('Amy Test').querySelector('app-money[data-tone="income"]')).not.toBeNull();
    });

    it('has one button on a row, the name, which opens that row’s popup', () => {
      show([amy()]);
      expect(rowOf('Amy Test').querySelectorAll('button').length).toBe(1);
      expect(buttonIn(rowOf('Amy Test'), 'Amy Test')!.getAttribute('aria-label')).toBe(
        'Open Amy Test',
      );
    });

    it('searches by name in any case, with a placeholder and no label above', () => {
      show([amy(), bob()]);
      const box = peopleCard()!.querySelector<HTMLInputElement>('input[type="search"]')!;
      expect(box.placeholder).toBe('Search people');
      expect(box.getAttribute('aria-label')).toBe('Search people');
      expect(peopleCard()!.querySelector('label')).toBeNull();
      type(box, 'aMy');
      fixture.detectChanges();
      expect(people()).toEqual(['Amy Test']);
      type(box, 'nobody');
      fixture.detectChanges();
      expect(peopleCard()!.querySelector('table')).toBeNull();
      expect(text()).toContain('Nobody matches');
    });

    it('says how to make the first person when there is none, while payees exist', () => {
      show([shop()]);
      expect(peopleCard()!.querySelector('table')).toBeNull();
      expect(text()).toContain('No people yet. Use Add person');
    });

    it('shows 25 at a time and says how many more there are', () => {
      show(
        Array.from({ length: 30 }, (_, i) =>
          party({ id: i + 1, kind: 'person', name: `Test Person ${String(i).padStart(2, '0')}` }),
        ),
      );
      expect(rowsIn(peopleCard()).length).toBe(25);
      buttonIn(peopleCard()!, 'Show 5 more')!.click();
      fixture.detectChanges();
      expect(rowsIn(peopleCard()).length).toBe(30);
      expect(buttonIn(peopleCard()!, 'Show 5 more')).toBeUndefined();
    });
  });

  describe('the popup of a row', () => {
    const actions = () =>
      [...dialog('app-party-popup')!.querySelectorAll<HTMLButtonElement>('.acts button')].map((b) =>
        flat(b),
      );

    it('is titled with the name, and offers a person four things', () => {
      show([amy(), shop()]);
      openRow('Amy Test');
      expect(
        flat(
          dialog('app-party-popup')!
            .closest('[role="dialog"]')!
            .querySelector('#dialog-frame-title'),
        ),
      ).toBe('Amy Test');
      expect(actions()).toEqual([
        'Rename',
        'Link payees',
        'Rows with this name',
        'Merge into another',
      ]);
    });

    it('offers a payee to be renamed or merged, and nothing to link', () => {
      show([amy(), shop()]);
      openRow('Test Shop');
      expect(actions()).toEqual(['Rename', 'Merge into another']);
    });

    it('opens the form to link payees to that person', () => {
      show([amy(), shop()]);
      openRow('Amy Test');
      buttonIn(dialog('app-party-popup')!, 'Link payees')!.click();
      tick();
      expect(dialog('app-party-popup')).toBeNull();
      expect(
        flat(
          dialog('app-add-person')!
            .closest('[role="dialog"]')!
            .querySelector('#dialog-frame-title'),
        ),
      ).toBe('Link payees to Amy Test');
    });

    it('opens the rows that carry the person’s name, asking the API for them', () => {
      show([amy()]);
      openRow('Amy Test');
      buttonIn(dialog('app-party-popup')!, 'Rows with this name')!.click();
      tick();
      http
        .expectOne((r) => r.url === '/api/people/2/name-suggestions')
        .flush({ items: [], total: 0 });
      tick();
      expect(
        flat(
          dialog('app-name-matches')!
            .closest('[role="dialog"]')!
            .querySelector('#dialog-frame-title'),
        ),
      ).toBe('Rows that carry Amy Test’s name');
    });

    it('puts focus on the first action and not on the close button, and gives it back to the row when it closes', () => {
      show([amy()]);
      document.body.appendChild(root());
      const opener = buttonIn(rowOf('Amy Test'), 'Amy Test')!;
      opener.focus();
      opener.click();
      tick();
      expect(document.activeElement?.closest('.acts')).not.toBeNull();
      dialog('app-party-popup')!
        .closest('[role="dialog"]')!
        .querySelector<HTMLButtonElement>('button[aria-label="Close"]')!
        .click();
      tick();
      expect(document.activeElement).toBe(opener);
      root().remove();
    });
  });

  describe('Payees card', () => {
    it('lists payees and institutions apart from people, with the kind, spent and received', () => {
      show([me(), amy(), shop(), bank()]);
      expect([...payeesCard()!.querySelectorAll('thead th')].map((h) => flat(h))).toEqual([
        'Payee',
        'Kind',
        'Spent',
        'Received',
        'Linked to',
        'Action',
      ]);
      expect(cells('Test Shop').slice(0, 5)).toEqual([
        'Test Shop',
        'Payee',
        formatInr(123450),
        '—',
        '—',
      ]);
      expect(cells('Test Bank')[1]).toBe('Institution');
    });

    it('shows received with its plus sign, and a dash where there is none', () => {
      show([party({ id: 1, name: 'Test Employer', credit_paise: 920000 })]);
      expect(cells('Test Employer').slice(2, 4)).toEqual([
        '—',
        formatInr(920000, { signed: true }),
      ]);
    });

    it('counts the payees in the card header', () => {
      show([amy(), shop(), bank()]);
      expect(flat(payeesCard()!.querySelector('.meta'))).toBe('2 payees');
    });

    describe('who the rows were given to', () => {
      it('names each person with how many of the payee’s rows are theirs', () => {
        show([
          party({
            id: 1,
            name: 'Test Shop',
            count: 5,
            linked: [
              { person_id: 2, name: 'Amy Test', rows: 3 },
              { person_id: 3, name: 'Bob Test', rows: 1 },
            ],
          }),
        ]);
        expect(
          [...rowOf('Test Shop').querySelectorAll('td.linked span')].map((x) => flat(x)),
        ).toEqual(['Amy Test · 3 of 5 rows', 'Bob Test · 1 of 5 rows']);
      });

      it('says 1 of 1 row in the singular', () => {
        show([
          party({
            id: 1,
            name: 'Test Shop',
            count: 1,
            linked: [{ person_id: 2, name: 'Amy Test', rows: 1 }],
          }),
        ]);
        expect(flat(rowOf('Test Shop').querySelector('td.linked'))).toBe('Amy Test · 1 of 1 row');
      });

      it('shows a dash when no row was given to a person', () => {
        show([shop()]);
        expect(flat(rowOf('Test Shop').querySelector('td.linked'))).toBe('—');
      });
    });

    describe('filters', () => {
      const chip = (label: string) =>
        [...payeesCard()!.querySelectorAll<HTMLButtonElement>('.chips button')].find(
          (b) => flat(b) === label,
        )!;
      const pick = (label: string) => {
        chip(label).click();
        fixture.detectChanges();
      };
      const spender = () =>
        party({
          id: 1,
          name: 'Test Shop',
          count: 4,
          debit_paise: 5000,
          linked: [{ person_id: 2, name: 'Amy Test', rows: 1 }],
        });
      const payer = () => party({ id: 4, name: 'Test Employer', count: 1, credit_paise: 90000 });

      it('has All, Has spends, Has income, Linked and Not linked, with All on', () => {
        show([spender(), payer()]);
        expect([...payeesCard()!.querySelectorAll('.chips button')].map((b) => flat(b))).toEqual([
          'All',
          'Has spends',
          'Has income',
          'Linked',
          'Not linked',
        ]);
        expect(chip('All').getAttribute('aria-pressed')).toBe('true');
        expect(payees()).toEqual(['Test Shop', 'Test Employer']);
      });

      it('keeps the payees with spends', () => {
        show([spender(), payer()]);
        pick('Has spends');
        expect(payees()).toEqual(['Test Shop']);
        expect(chip('Has spends').getAttribute('aria-pressed')).toBe('true');
        expect(flat(payeesCard()!.querySelector('.meta'))).toBe('1 of 2 payees');
      });

      it('keeps the payees with income', () => {
        show([spender(), payer()]);
        pick('Has income');
        expect(payees()).toEqual(['Test Employer']);
      });

      it('shows a payee that has both spends and income once', () => {
        show([party({ id: 1, name: 'Test Both', debit_paise: 10, credit_paise: 20 })]);
        pick('Has spends');
        expect(payees()).toEqual(['Test Both']);
        pick('Has income');
        expect(payees()).toEqual(['Test Both']);
      });

      it('keeps the linked ones, or those not linked', () => {
        show([spender(), payer()]);
        pick('Linked');
        expect(payees()).toEqual(['Test Shop']);
        pick('Not linked');
        expect(payees()).toEqual(['Test Employer']);
      });

      it('says so when a filter leaves nothing', () => {
        show([payer()]);
        pick('Linked');
        expect(payeesCard()!.querySelector('table')).toBeNull();
        expect(text()).toContain('No payee matches. Clear the search or pick another filter.');
      });
    });

    it('says so when there is no payee yet', () => {
      show([amy()]);
      expect(payeesCard()!.querySelector('table')).toBeNull();
      expect(text()).toContain('No payees yet');
    });

    it('shows 25 at a time and says how many more there are', () => {
      show(
        Array.from({ length: 30 }, (_, i) =>
          party({ id: i + 1, name: `Test Payee ${String(i).padStart(2, '0')}` }),
        ),
      );
      expect(rowsIn(payeesCard()).length).toBe(25);
      buttonIn(payeesCard()!, 'Show 5 more')!.click();
      fixture.detectChanges();
      expect(rowsIn(payeesCard()).length).toBe(30);
    });

    describe('search by name, UPI ID or narration', () => {
      const box = () => payeesCard()!.querySelector<HTMLInputElement>('input[type="search"]')!;
      const asked = (q: string) =>
        http.expectOne((r) => r.url === '/api/parties' && r.params.get('q') === q);

      it('has a box with a placeholder, in the row of the chips', () => {
        show([shop()]);
        expect(box().placeholder).toBe('Search payees');
        expect(box().getAttribute('aria-label')).toBe('Search payees');
        expect(payeesCard()!.querySelector('label')).toBeNull();
        expect(box().closest('.filters')!.querySelector('.chips')).not.toBeNull();
      });

      it('asks the API once typing stops, and shows only the payees it found', () => {
        show([shop(), bank()]);
        type(box(), 'paint tin');
        http.expectNone((r) => r.params.has('q'));
        vi.advanceTimersByTime(300);
        asked('paint tin').flush({ items: [party({ id: 1, name: 'Test Shop' }), amy()] });
        fixture.detectChanges();
        expect(payees()).toEqual(['Test Shop']);
        expect(flat(payeesCard()!.querySelector('.meta'))).toBe('1 of 2 payees');
      });

      it('keeps the totals the list has now, not the ones the answer carried', () => {
        show([shop(), bank()]);
        type(box(), 'x');
        vi.advanceTimersByTime(300);
        asked('x').flush({
          items: [party({ id: 1, name: 'Test Shop', count: 1, debit_paise: 1 })],
        });
        fixture.detectChanges();
        expect(cells('Test Shop')[2]).toBe(formatInr(123450));
      });

      it('says when nothing matches and what to try', () => {
        show([shop()]);
        type(box(), 'zzz');
        vi.advanceTimersByTime(300);
        asked('zzz').flush({ items: [] });
        fixture.detectChanges();
        expect(payeesCard()!.querySelector('table')).toBeNull();
        expect(text()).toContain('No payee matches');
      });

      it('goes back to every payee when the box is cleared, without asking', () => {
        show([shop(), bank()]);
        type(box(), 'x');
        vi.advanceTimersByTime(300);
        asked('x').flush({ items: [] });
        type(box(), '');
        vi.advanceTimersByTime(300);
        fixture.detectChanges();
        expect(payees()).toEqual(['Test Shop', 'Test Bank']);
      });

      it('shows the list as it is if the search fails to answer', () => {
        show([shop()]);
        type(box(), 'x');
        vi.advanceTimersByTime(300);
        asked('x').flush('down', { status: 500, statusText: 'Server Error' });
        fixture.detectChanges();
        expect(text()).toContain('Could not search');
      });
    });
  });

  describe('rename', () => {
    it('renames in a dialog and the row and the small note show it', () => {
      show([amy(), shop()]);
      open('Test Shop', 'Rename');
      const d = dialog('app-rename-party')!;
      const input = d.querySelector<HTMLInputElement>('#party-name')!;
      expect(input.value).toBe('Test Shop');
      type(input, '  Alpha Shop ');
      buttonIn(d, 'Save')!.click();
      const req = http.expectOne('/api/parties/1');
      expect(req.request.method).toBe('PATCH');
      expect(req.request.body).toEqual({ name: '  Alpha Shop ' });
      req.flush({ ...shop(), name: 'Alpha Shop' });
      tick();
      fixture.detectChanges();
      expect(dialog('app-rename-party')).toBeNull();
      expect(payees()).toEqual(['Alpha Shop']);
      expect(TestBed.inject(Snackbar).current()?.text).toBe('Renamed to Alpha Shop.');
    });

    it('says a rename again when the same words come twice, and not again when the page is opened later', () => {
      show([amy(), shop()]);
      const bar = TestBed.inject(Snackbar);
      for (let i = 0; i < 2; i++) {
        bar.current.set(null);
        TestBed.inject(PartiesService).rename(1, 'Alpha Shop').subscribe();
        http.expectOne('/api/parties/1').flush({ ...shop(), name: 'Alpha Shop' });
        TestBed.tick();
        expect(bar.current()?.text).toBe('Renamed to Alpha Shop.');
      }
      bar.current.set(null);
      fixture.destroy();
      fixture = TestBed.createComponent(People);
      fixture.detectChanges();
      TestBed.tick();
      http.expectOne('/api/parties').flush({ items: [] });
      fixture.detectChanges();
      expect(bar.current()).toBeNull();
      expect(text()).not.toContain('Renamed to');
    });

    it('renames a person', () => {
      show([amy(), bob()]);
      open('Bob Test', 'Rename');
      expect(dialog('app-rename-party')).not.toBeNull();
    });

    it('keeps the dialog open and says why when the server refuses', () => {
      show([amy(), bob()]);
      open('Bob Test', 'Rename');
      const d = dialog('app-rename-party')!;
      type(d.querySelector<HTMLInputElement>('#party-name')!, 'Amy Test');
      buttonIn(d, 'Save')!.click();
      http
        .expectOne('/api/parties/3')
        .flush(
          {
            detail: {
              code: 'name_taken',
              message: 'Another person has that name. Merge them instead.',
            },
          },
          { status: 409, statusText: 'Conflict' },
        );
      tick();
      expect(flat(d.querySelector('[role="alert"]'))).toBe(
        'Another person has that name. Merge them instead.',
      );
      expect(people()).toEqual(['Amy Test', 'Bob Test']);
    });
  });

  describe('merge', () => {
    const optionsOf = (d: HTMLElement) =>
      [...d.querySelectorAll<HTMLOptionElement>('#merge-into option')].slice(1).map((o) => flat(o));

    it('offers a person only other persons, and says so when there are none', () => {
      show([me(), amy(), shop()]);
      open('Amy Test', 'Merge into another');
      expect(flat(dialog('app-merge-party'))).toContain('There is no other person to merge into');
    });

    it('lists every other party but you as a target for a payee, with its type and rows', () => {
      show([me(), amy(), shop()]);
      open('Test Shop', 'Merge into another');
      expect(optionsOf(dialog('app-merge-party')!)).toEqual(['Amy Test (Person, 2 rows)']);
    });

    it('offers only persons as targets for a person', () => {
      show([amy(), bob(), shop()]);
      open('Amy Test', 'Merge into another');
      expect(optionsOf(dialog('app-merge-party')!)).toEqual(['Bob Test (Person, 0 rows)']);
    });

    it('says what will move, before anything is sent, and that it can be undone', () => {
      show([amy(), shop()]);
      open('Test Shop', 'Merge into another');
      const d = dialog('app-merge-party')!;
      expect(buttonIn(d, 'Review merge')!.disabled).toBe(true);
      expect(d.querySelector('.warn')).toBeNull();
      choose(d.querySelector<HTMLSelectElement>('#merge-into')!, '2');
      const w = flat(d.querySelector('.warn'));
      expect(w).toContain('4 rows and 3 aliases move to Amy Test.');
      expect(w).toContain('Test Shop is removed. Amy Test keeps its name and type.');
      expect(w).toContain('You see both sides first, and can undo it right after.');
      expect(w).not.toContain('cannot be undone');
      expect(buttonIn(d, 'Review merge')!.disabled).toBe(false);
    });

    it('opens the review of both sides instead of merging, and merges only on Confirm there', () => {
      show([amy(), shop()]);
      open('Test Shop', 'Merge into another');
      const d = dialog('app-merge-party')!;
      choose(d.querySelector<HTMLSelectElement>('#merge-into')!, '2');
      buttonIn(d, 'Review merge')!.click();
      tick();
      http.expectNone('/api/parties/1/merge');
      expect(dialog('app-merge-party')).toBeNull();
      const review = dialog('app-merge-review')!;
      expect(flat(review.closest('[role="dialog"]')!.querySelector('#dialog-frame-title'))).toBe(
        'Merge “Test Shop” into “Amy Test”',
      );
      http
        .expectOne('/api/parties/1/merge-preview?into=2')
        .flush({ series_before: 0, series_after: 0, shared: [] });
      http
        .expectOne((r) => r.url === '/api/transactions' && r.params.get('party_id') === '1')
        .flush({ items: [], total: 4, limit: 3, offset: 0 });
      http
        .expectOne((r) => r.url === '/api/transactions' && r.params.get('involving_id') === '2')
        .flush({ items: [], total: 2, limit: 3, offset: 0 });
      tick();
      buttonIn(review, 'Confirm merge')!.click();
      const req = http.expectOne('/api/parties/1/merge');
      expect(req.request.body).toEqual({ into: 2 });
      req.flush({ ...amy(), count: 6, debit_paise: 124450, aliases: 4, merge_id: 7 });
      tick();
      fixture.detectChanges();
      expect(dialog('app-merge-review')).toBeNull();
      expect(cells('Amy Test')).toEqual([
        'Amy Test',
        formatInr(124450),
        formatInr(250000, { signed: true }),
        '6',
      ]);
      expect(TestBed.inject(Snackbar).current()?.text).toBe('Merged Test Shop into Amy Test.');
    });
  });

  describe('May be one', () => {
    const offer = (sourceId: number, sourceName: string) => ({
      business_key: 'test_shop',
      business_name: 'Test Shop',
      source: party({ id: sourceId, name: sourceName, count: 3, debit_paise: 29700 }),
      target: party({ id: 1, name: 'Test Shop', count: 4 }),
      score: 80,
      reasons: [{ points: 80, text: 'Both are old payees of Test Shop' }],
    });
    const card = () => {
      inTab('May be one');
      return root().querySelector('section.offers') as HTMLElement | null;
    };

    function showWith(offers: ReturnType<typeof offer>[], names: unknown[] = []) {
      http.expectOne('/api/parties').flush({ items: [shop(), amy()] });
      http.expectOne('/api/parties/same-business').flush({ items: offers });
      http.expectOne('/api/parties/similar-names').flush({ items: names });
      fixture.detectChanges();
    }

    it('says it is looking, not that no pair may be one, until the pairs arrive', () => {
      http.expectOne('/api/parties').flush({ items: [shop(), amy()] });
      fixture.detectChanges();
      expect(flat(card())).toContain('Looking for pairs');
      expect(flat(card())).not.toContain('No pairs may be one');
      http.expectOne('/api/parties/same-business').flush({ items: [] });
      http.expectOne('/api/parties/similar-names').flush({ items: [] });
      fixture.detectChanges();
      expect(flat(card())).toContain('No pairs may be one');
      expect(flat(card())).not.toContain('Looking for pairs');
    });

    it('says no pair may be one when there are none', () => {
      showWith([]);
      expect(card()!.querySelector('.offer')).toBeNull();
      expect(flat(card())).toContain('No pairs may be one');
      expect(root().querySelector('.chips .chip .cnt')).toBeNull();
    });

    it('says so, and the list still works, when the offers cannot be loaded', () => {
      http.expectOne('/api/parties').flush({ items: [shop(), amy()] });
      http
        .expectOne('/api/parties/same-business')
        .flush('down', { status: 500, statusText: 'Server Error' });
      http.expectOne('/api/parties/similar-names').flush({ items: [] });
      fixture.detectChanges();
      expect(flat(card())).toContain('Could not read the pairs');
      expect(payees()).toEqual(['Test Shop']);
    });

    it('lists each offer as a row with both names, how many rows and how much each side has', () => {
      showWith([offer(5, 'Test Shop Old One'), offer(6, 'Test Shop Old Two')]);
      expect(flat(card()!.querySelector('h2'))).toBe('May be one');
      expect(flat(card()!.querySelector('app-badge'))).toBe('2 to review');
      const items = [...card()!.querySelectorAll('.offer')].map((o) => flat(o));
      expect(items[0]).toContain('Test Shop Old One and Test Shop');
      expect(items[0]).toContain('3 rows · ₹297.00 out and 4 rows');
      expect(flat(card()!.querySelector('.offer .rt'))).toBe('Test Shop Old One and Test Shop');
    });

    it('says what the offers are once under the heading, not in every row', () => {
      showWith([offer(5, 'Test Shop Old One'), offer(6, 'Test Shop Old Two')]);
      expect(card()!.querySelectorAll('.offers-note').length).toBe(1);
      expect(flat(card()!.querySelector('.offers-note'))).toContain(
        'the same name once case, spaces and titles are ignored',
      );
      expect(flat(card()!.querySelector('.offers-note'))).toContain('Nothing merges until you');
      expect(flat(card()!)).not.toContain('Both are old payees of Test Shop.');
    });

    it('names the business only where the offer is about one', () => {
      showWith([offer(5, 'Test Shop Old One')]);
      expect(flat(card()!.querySelector('.offer .why'))).toBe('+80 Both are old payees of Test Shop');
    });

    it('still opens the review for an offer from a server older than the page, which sends no score or reasons', () => {
      const { score, reasons, ...old } = offer(5, 'Test Shop Old One');
      expect([score, reasons.length]).toEqual([80, 1]);
      showWith([old as unknown as ReturnType<typeof offer>]);
      expect(card()!.querySelector('.offer .score, .offer .why')).toBeNull();
      buttonIn(card()!, 'Review both sides')!.click();
      tick();
      const review = dialog('app-merge-review')!;
      expect(review).not.toBeNull();
      expect(flat(review.querySelector('.why'))).toContain('These two look alike enough to be one.');
      expect(review.querySelector('.score')).toBeNull();
      http
        .expectOne('/api/parties/5/merge-preview?into=1')
        .flush({ series_before: 0, series_after: 0, shared: [] });
      http
        .match((r) => r.url === '/api/transactions')
        .forEach((r) => r.flush({ items: [], total: 0, limit: 3, offset: 0 }));
    });

    it('shows the first five and offers the rest ten at a time, so the tables stay near the top', () => {
      showWith(Array.from({ length: 23 }, (_, i) => offer(10 + i, `Test Shop Old ${i}`)));
      expect(flat(card()!.querySelector('app-badge'))).toBe('23 to review');
      expect(card()!.querySelectorAll('.offer').length).toBe(5);
      buttonIn(card()!, 'Show 10 more')!.click();
      fixture.detectChanges();
      expect(card()!.querySelectorAll('.offer').length).toBe(15);
      buttonIn(card()!, 'Show 8 more')!.click();
      fixture.detectChanges();
      expect(card()!.querySelectorAll('.offer').length).toBe(23);
      expect(buttonIn(card()!, 'Show 8 more')).toBeUndefined();
    });

    it('shows no button for more when there are five or fewer', () => {
      showWith(Array.from({ length: 5 }, (_, i) => offer(10 + i, `Test Shop Old ${i}`)));
      expect(
        [...card()!.querySelectorAll('button')].some((b) => /^Show \d+ more$/.test(flat(b))),
      ).toBe(false);
    });

    it('makes Keep apart the quiet answer, with Review both sides first', () => {
      showWith([offer(5, 'Test Shop Old One')]);
      const buttons = [...card()!.querySelectorAll('.offer .actions button')];
      expect(buttons.map((b) => flat(b))).toEqual(['Review both sides', 'Keep apart']);
      expect(buttons[0].classList.contains('primary')).toBe(true);
      expect(buttons[1].classList.contains('quiet')).toBe(true);
    });

    it('opens the review of both sides for the offer chosen, and merges nothing', () => {
      showWith([offer(5, 'Test Shop Old One')]);
      buttonIn(card()!, 'Review both sides')!.click();
      tick();
      expect(
        flat(
          dialog('app-merge-review')!
            .closest('[role="dialog"]')!
            .querySelector('#dialog-frame-title'),
        ),
      ).toBe('May be one business');
      http
        .expectOne('/api/parties/5/merge-preview?into=1')
        .flush({ series_before: 0, series_after: 0, shared: [] });
      http
        .expectOne((r) => r.url === '/api/transactions' && r.params.get('party_id') === '5')
        .flush({ items: [], total: 3, limit: 3, offset: 0 });
      http
        .expectOne((r) => r.url === '/api/transactions' && r.params.get('party_id') === '1')
        .flush({ items: [], total: 4, limit: 3, offset: 0 });
      http.expectNone('/api/parties/5/merge');
      expect(buttonIn(dialog('app-merge-review')!, 'Keep apart')).not.toBeUndefined();
    });

    it('names each button for its offer, so a screen reader can tell them apart', () => {
      showWith([offer(5, 'Test Shop Old One')]);
      expect(card()!.querySelector('button')!.getAttribute('aria-label')).toBe(
        'Review “Test Shop Old One” and “Test Shop”',
      );
      expect(buttonIn(card()!, 'Keep apart')!.getAttribute('aria-label')).toBe(
        'Keep “Test Shop Old One” and “Test Shop” apart',
      );
    });

    it('keeps a pair apart from the card: the offer goes, the count follows, and Undo offers it again', () => {
      showWith([offer(5, 'Test Shop Old One'), offer(6, 'Test Shop Old Two')]);
      buttonIn(card()!, 'Keep apart')!.click();
      const req = http.expectOne('/api/parties/5/keep-apart');
      expect(req.request.body).toEqual({ other: 1 });
      req.flush({ id: 5, other: 1 });
      http
        .expectOne('/api/parties/same-business')
        .flush({ items: [offer(6, 'Test Shop Old Two')] });
      http.expectOne('/api/parties/similar-names').flush({ items: [] });
      fixture.detectChanges();
      expect(flat(card()!.querySelector('app-badge'))).toBe('1 to review');
      expect(flat(card()!)).not.toContain('Test Shop Old One');
      const bar = TestBed.inject(Snackbar);
      expect(bar.current()?.text).toBe(
        'Kept apart. “Test Shop Old One” and “Test Shop” will not be offered again.',
      );
      bar.undo();
      http.expectOne('/api/parties/5/keep-apart/1').flush({ id: 5, other: 1 });
      http
        .expectOne('/api/parties/same-business')
        .flush({ items: [offer(5, 'Test Shop Old One'), offer(6, 'Test Shop Old Two')] });
      http.expectOne('/api/parties/similar-names').flush({ items: [] });
      fixture.detectChanges();
      expect(flat(card()!.querySelector('app-badge'))).toBe('2 to review');
    });

    it('says why when the pair cannot be kept apart, and keeps the offer', () => {
      showWith([offer(5, 'Test Shop Old One')]);
      buttonIn(card()!, 'Keep apart')!.click();
      http
        .expectOne('/api/parties/5/keep-apart')
        .flush(
          { detail: { code: 'unknown_party', message: 'That party no longer exists.' } },
          { status: 404, statusText: 'Not Found' },
        );
      fixture.detectChanges();
      expect(TestBed.inject(Snackbar).current()?.text).toBe('That party no longer exists.');
      expect(card()!.querySelectorAll('.offer').length).toBe(1);
    });

    describe('payees whose names fit', () => {
      const fit = (level: 1 | 2, source: Party, target: Party) => ({
        level,
        source,
        target,
        ...(level === 1 ? SAME : INITIALS),
      });
      const ravi = () => party({ id: 21, kind: 'person', name: 'Ravi Kumar', count: 5 });
      const rKumar = () => party({ id: 20, kind: 'person', name: 'R Kumar', count: 1 });
      const cafe = () => party({ id: 31, name: 'Test Cafe', count: 6 });
      const cafeOld = () => party({ id: 30, name: 'TEST CAFE', count: 2 });

      function showNames(names: ReturnType<typeof fit>[]) {
        http.expectOne('/api/parties').flush({ items: [shop(), amy()] });
        http.expectOne('/api/parties/same-business').flush({ items: [] });
        http.expectOne('/api/parties/similar-names').flush({ items: names });
        fixture.detectChanges();
      }

      it('lists a pair of people and a pair of payees together, and counts both', () => {
        showNames([fit(2, rKumar(), ravi()), fit(1, cafeOld(), cafe())]);
        expect(
          [...card()!.querySelectorAll('.offer')].map((o) => flat(o.querySelector('.rt'))),
        ).toEqual(['R Kumar and Ravi Kumar', 'TEST CAFE and Test Cafe']);
        expect(flat(card()!.querySelector('app-badge'))).toBe('2 to review');
      });

      it('shows the score with a bar, and each reason with its points, in the row', () => {
        showNames([fit(2, rKumar(), ravi())]);
        const row = card()!.querySelector('.offer')!;
        expect(flat(row.querySelector('.score'))).toBe('Score 50 of 100');
        expect(row.querySelector<HTMLElement>('.meter i')!.style.width).toBe('50%');
        expect(flat(row.querySelector('.why'))).toBe(
          '+50 One name has an initial where the other has the whole word',
        );
      });

      it('scores the same name higher than a close one', () => {
        showNames([fit(1, cafeOld(), cafe()), fit(2, rKumar(), ravi())]);
        expect(
          [...card()!.querySelectorAll('.offer .score')].map((s) => flat(s)),
        ).toEqual(['Score 70 of 100', 'Score 50 of 100']);
      });

      it('offers one payee against two others as two cards', () => {
        showNames([
          fit(1, rKumar(), ravi()),
          fit(1, rKumar(), party({ id: 22, kind: 'person', name: 'Ravi  Kumar', count: 3 })),
        ]);
        expect(card()!.querySelectorAll('.offer').length).toBe(2);
      });

      it('opens the review with the names as the reason, and merges nothing', () => {
        showNames([fit(2, rKumar(), ravi())]);
        buttonIn(card()!, 'Review both sides')!.click();
        tick();
        const review = dialog('app-merge-review')!;
        expect(flat(review.closest('[role="dialog"]')!.querySelector('#dialog-frame-title'))).toBe(
          'May be one person',
        );
        expect(flat(review.querySelector('.why'))).toContain(
          'One name has an initial where the other has the whole word',
        );
        expect(flat(review.querySelector('.score'))).toBe('Score 50 of 100');
        expect(flat(review.querySelector('.reasons'))).toContain('+50');
        http
          .expectOne('/api/parties/20/merge-preview?into=21')
          .flush({ series_before: 0, series_after: 0, shared: [] });
        http
          .match((r) => r.url === '/api/transactions')
          .forEach((r) => r.flush({ items: [], total: 0, limit: 3, offset: 0 }));
        http.expectNone('/api/parties/20/merge');
        expect(buttonIn(review, 'Keep apart')).not.toBeUndefined();
      });

      it('keeps such a pair apart from the card with the same answer as any offer', () => {
        showNames([fit(2, rKumar(), ravi())]);
        buttonIn(card()!, 'Keep apart')!.click();
        const req = http.expectOne('/api/parties/20/keep-apart');
        expect(req.request.body).toEqual({ other: 21 });
        req.flush({ id: 20, other: 21 });
        http.expectOne('/api/parties/same-business').flush({ items: [] });
        http.expectOne('/api/parties/similar-names').flush({ items: [] });
        fixture.detectChanges();
        expect(card()!.querySelector('.offer')).toBeNull();
      });
    });
  });
});
