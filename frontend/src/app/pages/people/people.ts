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
import { Subscription } from 'rxjs';
import { Offer, Party, PartyKind } from '../../models/party';
import { PartiesService, partyReason } from '../../parties.service';
import { Badge } from '../../shared/badge';
import { FRAME_CONFIG } from '../../shared/dialog-frame';
import { EmptyState } from '../../shared/empty-state';
import { Icon } from '../../shared/icon';
import { InfoButton } from '../../shared/info';
import { formatInr } from '../../shared/inr';
import { Money } from '../../shared/money';
import { ResultService } from '../../shared/result-dialog';
import { Snackbar } from '../../shared/snackbar';
import { AddPerson, AddPersonData } from './add-person';
import { MergeParty, MergePartyData } from './merge-party';
import { NameMatches, NameMatchesData } from './name-matches';
import { MergeReview, MergeReviewData } from './merge-review';
import { closeness } from './name-closeness';
import { PartyAction, PartyPopup, PartyPopupData } from './party-popup';
import { RenameParty, RenamePartyData } from './rename-party';
import { ImportLauncher } from '../../shared/open-import';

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
// A popup opens on its first field, not on the Close button that comes before it.
const FIRST_FIELD = '#new-person-name, #payee-search';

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
  imports: [Badge, EmptyState, Icon, InfoButton, Money],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './people.scss',
  templateUrl: './people.html',
})
export class People implements OnInit {
  protected readonly svc = inject(PartiesService);
  protected readonly importer = inject(ImportLauncher);
  private readonly dialogs = inject(Dialog);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly bar = inject(Snackbar);
  private readonly results = inject(ResultService);

  protected readonly filters = FILTERS;
  protected readonly peopleQuery = signal('');
  protected readonly payeeQuery = signal('');
  protected readonly payeeFilter = signal<PayeeFilter>('all');
  protected readonly offerLimit = signal(OFFERS_SHOWN);
  protected readonly peopleLimit = signal(PAGE);
  protected readonly payeeLimit = signal(PAGE);
  // What the API found for the words typed in the payee search; null while the box is empty.
  private readonly payeeFound = signal<Party[] | null>(null);
  protected readonly searching = signal(false);
  protected readonly searchFailed = signal(false);
  // The offer being kept apart; its buttons wait for the answer.
  protected readonly keeping = signal<number | null>(null);
  protected readonly finding = signal(false);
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
    this.svc.load();
    this.svc.loadOffers();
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
      this.results.show(
        n === null
          ? {
              found: false,
              title: 'Could not look for matches',
              body: 'Check that the local API is running, then try again.',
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

  // What is specific to this pair; what every offer has in common is said once under the heading.
  protected offerReason(o: Offer): string {
    if ('business_name' in o) return `Same business: ${o.business_name}`;
    if (o.level === 1) return '';
    const how = closeness(o.source.name, o.target.name);
    return how ? how.charAt(0).toUpperCase() + how.slice(1) : '';
  }

  // "3 rows · ₹297.00 out": what one side of an offer holds, money out and in apart.
  protected figures(p: Party): string {
    const parts = [`${p.count} ${p.count === 1 ? 'row' : 'rows'}`];
    if (p.debit_paise > 0) parts.push(`${formatInr(p.debit_paise)} out`);
    if (p.credit_paise > 0) parts.push(`${formatInr(p.credit_paise)} in`);
    return parts.join(' · ');
  }

  protected offerWhy(o: Offer): string {
    if ('business_name' in o) return `Both are old payees of ${o.business_name}.`;
    if (o.level === 1) return 'The names are the same once case, spaces and titles are ignored.';
    const how = closeness(o.source.name, o.target.name);
    return how
      ? `The names are close: ${how}`
      : 'The names are close: the same words in another order, initials, or one letter off.';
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
