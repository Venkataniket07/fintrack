import { Dialog } from '@angular/cdk/dialog';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { ActivatedRoute } from '@angular/router';
import { Subscription } from 'rxjs';
import { Offer, Party, PartyKind, RecentChange } from '../../models/party';
import { PartiesService, partyReason } from '../../parties.service';
import { Badge } from '../../shared/badge';
import { checkedDay } from '../../shared/date';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { EmptyState } from '../../shared/empty-state';
import { Icon } from '../../shared/icon';
import { InfoButton } from '../../shared/info';
import { formatInr } from '../../shared/inr';
import { Money } from '../../shared/money';
import { ScoreFill } from '../../shared/score-fill';
import { ResultService } from '../../shared/result-dialog';
import { Snackbar } from '../../shared/snackbar';
import { AddPerson, AddPersonData } from './add-person';
import { MergeParty, MergePartyData } from './merge-party';
import { NameMatches, NameMatchesData } from './name-matches';
import { MergeReview, MergeReviewData } from './merge-review';
import { PartyAction, PartyPopup, PartyPopupData } from './party-popup';
import { RenameParty, RenamePartyData } from './rename-party';
import { ImportLauncher } from '../../shared/open-import';
import { ApiFault } from '../../api-fault';
import { LoadFailure } from '../../shared/load-failure';

const KIND_LABEL: Record<PartyKind, string> = {
  self: 'You',
  person: 'Person',
  merchant: 'Payee',
  institution: 'Institution',
};

// The Kind column of the payee list. The data only tells a payee from a bank, so nothing more is claimed.
const PAYEE_KIND: Record<PartyKind, string> = {
  self: 'You',
  person: 'Person',
  merchant: 'Payee',
  institution: 'Institution',
};

// What a pair of the same kind may be one of, for an offer made from their names.
const NOUN: Record<PartyKind, string> = {
  self: 'person',
  person: 'person',
  merchant: 'payee',
  institution: 'institution',
};

// Each list shows this many at a time; hundreds of payees are reached through the search.
const PAGE = 25;
const PAUSE_MS = 250;
// The offers are a short list to decide on, so the tables below stay in reach: five, then ten more at a time.
const OFFERS_SHOWN = 5;
const OFFER_STEP = 10;
const RECENT_SHOWN = 5;
// A popup opens on its first field, not on the Close button that comes before it.
const FIRST_FIELD = '#new-person-name, #payee-search';

type Tab = 'people' | 'payees' | 'offers' | 'recent';

const TABS: readonly { key: Tab; label: string }[] = [
  { key: 'people', label: 'People' },
  { key: 'payees', label: 'Payees' },
  { key: 'offers', label: 'May be one' },
  { key: 'recent', label: 'Recent links' },
];

type PayeeFilter = 'all' | 'spend' | 'income' | 'linked' | 'unlinked';

const FILTERS: { key: PayeeFilter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'spend', label: 'Has spends' },
  { key: 'income', label: 'Has income' },
  { key: 'linked', label: 'Linked' },
  { key: 'unlinked', label: 'Not linked' },
];

const KEEPS: Record<PayeeFilter, (p: Party) => boolean> = {
  all: () => true,
  spend: (p) => p.debit_paise > 0,
  income: (p) => p.credit_paise > 0,
  linked: (p) => p.linked.length > 0,
  unlinked: (p) => p.linked.length === 0,
};

// The people you know and the payees the importer found, on one page. A payee's rows are given to a person with Add
// person or Link payees; a payee that is really another payee is merged. Your own party is not listed.
@Component({
  selector: 'app-people',
  imports: [LoadFailure, Badge, EmptyState, Icon, InfoButton, Money, ScoreFill],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './people.scss',
  templateUrl: './people.html',
})
export class People implements OnInit {
  protected readonly svc = inject(PartiesService);
  protected readonly importer = inject(ImportLauncher);
  private readonly dialogs = inject(Dialog);
  private readonly route = inject(ActivatedRoute);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly bar = inject(Snackbar);
  private readonly fault = inject(ApiFault);
  private readonly results = inject(ResultService);

  protected readonly filters = FILTERS;
  protected readonly tabs = TABS;
  protected readonly tab = signal<Tab>('people');
  protected readonly peopleQuery = signal('');
  protected readonly payeeQuery = signal('');
  protected readonly payeeFilter = signal<PayeeFilter>('all');
  protected readonly offerLimit = signal(OFFERS_SHOWN);
  protected readonly recentLimit = signal(RECENT_SHOWN);
  // The link or merge being undone; its button waits for the answer.
  protected readonly undoing = signal<string | null>(null);
  protected readonly peopleLimit = signal(PAGE);
  protected readonly payeeLimit = signal(PAGE);
  // What the API found for the words typed in the payee search; null while the box is empty.
  private readonly payeeFound = signal<Party[] | null>(null);
  protected readonly searching = signal(false);
  protected readonly searchFailed = signal(false);
  // The offer being kept apart; its buttons wait for the answer.
  protected readonly keeping = signal<number | null>(null);
  protected readonly finding = signal(false);
  protected readonly checkedText = computed(() => {
    const at = this.svc.lastChecked();
    return at ? checkedDay(at) : '';
  });
  private timer: ReturnType<typeof setTimeout> | undefined;
  private lookup: Subscription | undefined;

  private readonly others = computed(() => this.svc.parties().filter((p) => p.kind !== 'self'));
  protected readonly total = computed(() => this.others().length);
  private readonly persons = computed(() => this.others().filter((p) => p.kind === 'person'));
  private readonly payees = computed(() => this.others().filter((p) => p.kind !== 'person'));
  protected readonly peopleCount = computed(() => this.persons().length);
  protected readonly payeeCount = computed(() => this.payees().length);

  protected readonly visiblePeople = computed(() => {
    const q = this.peopleQuery().trim().toLowerCase();
    return this.persons().filter((p) => p.name.toLowerCase().includes(q));
  });
  // The API's answer, kept up to date with renames and merges made since it came, then narrowed by the chip.
  protected readonly visiblePayees = computed(() => {
    const found = this.payeeFound();
    const byId = new Map(this.others().map((p) => [p.id, p]));
    const list =
      found === null
        ? this.payees()
        : found.map((f) => byId.get(f.id)).filter((p): p is Party => !!p && p.kind !== 'person');
    return list.filter(KEEPS[this.payeeFilter()]);
  });
  protected readonly shownOffers = computed(() => this.svc.offers().slice(0, this.offerLimit()));
  protected readonly moreOffers = computed(
    () => this.svc.offers().length - this.shownOffers().length,
  );
  protected readonly nextOffers = computed(() => Math.min(OFFER_STEP, this.moreOffers()));
  protected readonly shownRecent = computed(() => this.svc.recent().slice(0, this.recentLimit()));
  protected readonly moreRecent = computed(
    () => this.svc.recent().length - this.shownRecent().length,
  );
  protected readonly nextRecent = computed(() => Math.min(OFFER_STEP, this.moreRecent()));
  protected readonly shownPeople = computed(() =>
    this.visiblePeople().slice(0, this.peopleLimit()),
  );
  protected readonly shownPayees = computed(() => this.visiblePayees().slice(0, this.payeeLimit()));
  protected readonly morePeople = computed(
    () => this.visiblePeople().length - this.shownPeople().length,
  );
  protected readonly morePayees = computed(
    () => this.visiblePayees().length - this.shownPayees().length,
  );
  // "6 payees", or "2 of 6 payees" while a search or a chip leaves some out.
  protected readonly payeeMeta = computed(() => {
    const n = this.visiblePayees().length;
    const all = this.payeeCount();
    const noun = all === 1 ? 'payee' : 'payees';
    return n === all ? `${all} ${noun}` : `${n} of ${all} ${noun}`;
  });

  constructor() {
    inject(DestroyRef).onDestroy(() => {
      clearTimeout(this.timer);
      this.lookup?.unsubscribe();
    });
  }

  ngOnInit() {
    // A link from elsewhere can name the tab (?tab=offers); anything else opens on People.
    const asked = this.route.snapshot.queryParamMap.get('tab');
    const found = TABS.find((t) => t.key === asked);
    if (found) this.tab.set(found.key);
    this.svc.load();
    this.svc.loadOffers();
    this.svc.loadChecked();
    this.svc.loadRecent();
  }

  protected show(key: Tab) {
    this.tab.set(key);
  }

  // The amber count on May be one, as on Suggested in Transfers.
  protected tabCount(key: Tab): number {
    return key === 'offers' ? this.svc.offers().length : 0;
  }

  // " · 3" after Recent links; nothing before it is known or when there are none.
  protected tabNote(key: Tab): string {
    const n = this.svc.recent().length;
    return key === 'recent' && n > 0 ? ` · ${n}` : '';
  }

  protected payeeKind(kind: PartyKind): string {
    return PAYEE_KIND[kind];
  }

  protected searchPeople(e: Event) {
    this.peopleQuery.set((e.target as HTMLInputElement).value);
    this.peopleLimit.set(PAGE);
  }

  protected filterPayees(key: PayeeFilter) {
    this.payeeFilter.set(key);
    this.payeeLimit.set(PAGE);
  }

  // Name, UPI IDs and narrations are searched by the API, once typing stops. An older answer never replaces a newer one.
  protected searchPayees(e: Event) {
    const text = (e.target as HTMLInputElement).value;
    this.payeeQuery.set(text);
    this.payeeLimit.set(PAGE);
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.lookFor(text), PAUSE_MS);
  }

  private lookFor(text: string) {
    this.lookup?.unsubscribe();
    this.searchFailed.set(false);
    if (!text.trim()) {
      this.payeeFound.set(null);
      this.searching.set(false);
      return;
    }
    this.searching.set(true);
    this.lookup = this.svc.search(text).subscribe({
      next: (list) => {
        this.payeeFound.set(list);
        this.searching.set(false);
      },
      error: () => {
        this.payeeFound.set(null);
        this.searching.set(false);
        this.searchFailed.set(true);
      },
    });
  }

  protected showMoreOffers() {
    this.offerLimit.update((n) => n + OFFER_STEP);
  }

  protected showMoreRecent() {
    this.recentLimit.update((n) => n + OFFER_STEP);
  }

  protected recentKey(c: RecentChange): string {
    return `${c.kind}-${c.id}`;
  }

  protected recentTitle(c: RecentChange): string {
    if (c.kind === 'merge') return `“${c.source}” merged into ${c.name}`;
    const quoted = c.payees.map((p) => `“${p}”`);
    if (quoted.length === 0) {
      return c.upi_ids > 0
        ? `${c.upi_ids} UPI ${c.upi_ids === 1 ? 'ID' : 'IDs'} linked to ${c.name}`
        : `Rows linked to ${c.name}`;
    }
    const list =
      quoted.length === 1
        ? quoted[0]
        : `${quoted.slice(0, -1).join(', ')} and ${quoted[quoted.length - 1]}`;
    return `${quoted.length === 1 ? 'Payee' : 'Payees'} ${list} linked to ${c.name}`;
  }

  protected recentSub(c: RecentChange): string {
    const when = `You confirmed on ${checkedDay(c.at)}`;
    const plural = (n: number, one: string) => `${n} ${n === 1 ? one : `${one}s`}`;
    if (c.kind === 'merge') {
      return `${when} · ${plural(c.names, 'name')}, ${plural(c.rows, 'row')} moved`;
    }
    return c.rows > 0 ? `${when} · ${plural(c.rows, 'row')} got the person` : when;
  }

  protected undoRecent(c: RecentChange) {
    if (this.undoing() !== null) return;
    this.undoing.set(this.recentKey(c));
    const failed = (e: HttpErrorResponse) => {
      this.undoing.set(null);
      this.bar.show(partyReason(e));
    };
    if (c.kind === 'link') {
      this.svc.undoLink(c.id).subscribe({
        next: (u) => {
          this.undoing.set(null);
          const back = `${u.restored} ${u.restored === 1 ? 'row' : 'rows'} went back`;
          const left = u.kept > 0 ? `; ${u.kept} changed since and ${u.kept === 1 ? 'was' : 'were'} left` : '';
          this.bar.show(`Link undone. ${back}${left}.`);
        },
        error: failed,
      });
      return;
    }
    this.svc.undoMerge(c.id).subscribe({
      next: (u) => {
        this.undoing.set(null);
        const left =
          u.kept.length > 0
            ? ` ${u.kept.length} ${u.kept.length === 1 ? 'thing' : 'things'} changed since and stayed where they are.`
            : '';
        this.bar.show(`Merge undone. “${c.source}” is back.${left}`);
      },
      error: failed,
    });
  }

  protected showMorePeople() {
    this.peopleLimit.update((n) => n + PAGE);
  }

  protected showMorePayees() {
    this.payeeLimit.update((n) => n + PAGE);
  }

  // The pairs are worked out on every read, so asking again is how new ones are found.
  protected find() {
    if (this.finding()) return;
    this.finding.set(true);
    this.svc.readOffers().subscribe((n) => {
      this.finding.set(false);
      if (n !== null) this.svc.markChecked();
      this.results.show(
        n === null
          ? {
              found: false,
              title: 'Could not look for matches',
              body: this.fault.hint(),
            }
          : n === 0
            ? {
                found: false,
                title: 'No pairs that may be one',
                body: 'No two names or payees look alike enough to offer. Pairs you kept apart are not offered again.',
              }
            : {
                found: true,
                title: `Found ${n} ${n === 1 ? 'pair' : 'pairs'} that may be one`,
                body: 'They are under “May be one”. Nothing is merged until you review both sides and confirm.',
              },
      );
    });
  }

  protected addPerson(opener: HTMLElement) {
    this.dialogs.open<boolean>(AddPerson, {
      ...FRAME_CONFIG,
      autoFocus: FIRST_FIELD,
      restoreFocus: opener,
    });
  }

  // One popup for a row; what it offers opens the form for it.
  protected openRow(p: Party, opener: HTMLElement) {
    const data: PartyPopupData = { party: p, kind: KIND_LABEL[p.kind] };
    const ref = this.dialogs.open<PartyAction>(PartyPopup, {
      ...FRAME_CONFIG,
      data,
      autoFocus: '.acts button',
      restoreFocus: opener,
    });
    ref.closed.subscribe((action) => {
      if (action === 'rename') this.rename(p);
      else if (action === 'link') this.linkPayees(p);
      else if (action === 'matches') this.nameMatches(p);
      else if (action === 'merge') this.merge(p);
    });
  }

  // One payee's rows to tick and give to a person, from the payee's own row.
  protected linkRows(p: Party, opener: HTMLElement) {
    const data: AddPersonData = { payee: p };
    this.dialogs.open<boolean>(AddPerson, {
      ...FRAME_CONFIG,
      autoFocus: 'dialog',
      data,
      restoreFocus: opener,
    });
  }

  private linkPayees(p: Party) {
    const data: AddPersonData = { person: p };
    const opener = this.host.nativeElement.querySelector<HTMLElement>(`[data-open="${p.id}"]`);
    this.dialogs.open<boolean>(AddPerson, {
      ...FRAME_CONFIG,
      autoFocus: FIRST_FIELD,
      data,
      restoreFocus: opener ?? true,
    });
  }

  private nameMatches(p: Party) {
    const data: NameMatchesData = { person: p };
    const opener = this.host.nativeElement.querySelector<HTMLElement>(`[data-open="${p.id}"]`);
    this.dialogs.open<boolean>(NameMatches, {
      ...FRAME_CONFIG,
      autoFocus: 'dialog',
      data,
      restoreFocus: opener ?? true,
    });
  }

  private rename(p: Party) {
    const data: RenamePartyData = { party: p };
    this.dialogs.open<boolean>(RenameParty, this.options(data, p.id));
  }

  private merge(p: Party) {
    // A person is only merged into another person; anyone else may be merged into any party but you.
    const candidates = this.others().filter(
      (c) => c.id !== p.id && (p.kind !== 'person' || c.kind === 'person'),
    );
    const data: MergePartyData = {
      party: p,
      candidates,
      noTarget: 'There is no other person to merge into. Add the person first.',
      kindLabel: (k) => KIND_LABEL[k],
      opener:
        this.host.nativeElement.querySelector<HTMLElement>(`[data-open="${p.id}"]`) ?? undefined,
    };
    this.dialogs.open<boolean>(MergeParty, this.options(data, p.id));
  }

  protected review(o: Offer, opener: HTMLElement) {
    const data: MergeReviewData = {
      source: o.source,
      target: o.target,
      title: `May be one ${this.offerNoun(o)}`,
      why: this.offerWhy(o),
      score: o.score,
      reasons: o.reasons,
      kindLabel: (k) => KIND_LABEL[k],
      canKeepApart: true,
    };
    this.dialogs.open(MergeReview, {
      ...FRAME_CONFIG,
      autoFocus: 'dialog',
      data,
      restoreFocus: opener,
    });
  }

  // "These two are not one business", straight from the card; Undo offers the pair again.
  private offerNoun(o: Offer): string {
    return 'business_name' in o ? 'business' : NOUN[o.source.kind];
  }

  // "3 rows · ₹297.00 out": what one side of an offer holds, money out and in apart.
  protected figures(p: Party): string {
    const parts = [`${p.count} ${p.count === 1 ? 'row' : 'rows'}`];
    if (p.debit_paise > 0) parts.push(`${formatInr(p.debit_paise)} out`);
    if (p.credit_paise > 0) parts.push(`${formatInr(p.credit_paise)} in`);
    return parts.join(' · ');
  }

  // The reasons as one sentence for the review popup; the row lists them with their points.
  protected offerWhy(o: Offer): string {
    const reasons = (o.reasons ?? []).map((r) => `${r.text}.`);
    return reasons.length > 0 ? reasons.join(' ') : 'These two look alike enough to be one.';
  }

  protected offerKey(o: Offer): string {
    return `${o.source.id}-${o.target.id}`;
  }

  protected keepApart(o: Offer) {
    if (this.keeping() !== null) return;
    this.keeping.set(o.source.id);
    this.svc.keepApart(o.source.id, o.target.id).subscribe({
      next: () => {
        this.keeping.set(null);
        this.bar.show(
          `Kept apart. “${o.source.name}” and “${o.target.name}” will not be offered again.`,
          {
            run: () =>
              this.svc.undoKeepApart(o.source.id, o.target.id).subscribe({
                next: () =>
                  this.bar.show(
                    `Taken back. “${o.source.name}” and “${o.target.name}” may be offered again.`,
                  ),
                error: (e: HttpErrorResponse) => this.bar.show(partyReason(e)),
              }),
          },
        );
      },
      error: (e: HttpErrorResponse) => {
        this.keeping.set(null);
        this.bar.show(partyReason(e));
      },
    });
  }

  private options(data: object, id: number) {
    const opener = this.host.nativeElement.querySelector<HTMLElement>(`[data-open="${id}"]`);
    return {
      data,
      panelClass: 'ft-dialog',
      backdropClass: 'ft-dialog-backdrop',
      ariaLabelledBy: 'party-dialog-title',
      restoreFocus: opener ?? true,
    };
  }
}
