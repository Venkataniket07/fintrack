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
import { InfoButton } from '../../shared/info';
import { Money } from '../../shared/money';
import { ResultService } from '../../shared/result-dialog';
import { Snackbar } from '../../shared/snackbar';
import { AddPerson, AddPersonData } from './add-person';
import { MergeParty, MergePartyData } from './merge-party';
import { NameMatches, NameMatchesData } from './name-matches';
import { MergeReview, MergeReviewData } from './merge-review';
import { RenameParty, RenamePartyData } from './rename-party';
import { ImportLauncher } from '../../shared/open-import';

const KIND_LABEL: Record<PartyKind, string> = {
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

// The list shows this many at a time; hundreds of payees are reached through the search.
const PAGE = 25;
const PAUSE_MS = 250;

type Tab = 'people' | 'payees';

// The people you know, and, apart from them, the payees the importer found. A payee's rows are given to a person
// with Add person or Link payees; a payee that is really another payee is merged. Your own party is not listed.
@Component({
  selector: 'app-people',
  imports: [Badge, EmptyState, InfoButton, Money],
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

  protected readonly tab = signal<Tab>('people');
  protected readonly peopleQuery = signal('');
  protected readonly payeeQuery = signal('');
  protected readonly limit = signal(PAGE);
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
  // The API's answer, kept up to date with renames and merges made since it came.
  protected readonly visiblePayees = computed(() => {
    const found = this.payeeFound();
    if (found === null) return this.payees();
    const byId = new Map(this.others().map((p) => [p.id, p]));
    return found.map((f) => byId.get(f.id)).filter((p): p is Party => !!p && p.kind !== 'person');
  });
  // A pair of people shows with the people, a pair of payees with the payees.
  protected readonly offersHere = computed(() =>
    this.svc.offers().filter((o) => (o.source.kind === 'person') === (this.tab() === 'people')),
  );
  protected readonly visible = computed(() => (this.tab() === 'people' ? this.visiblePeople() : this.visiblePayees()));
  protected readonly shown = computed(() => this.visible().slice(0, this.limit()));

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

  protected label(kind: PartyKind): string {
    return KIND_LABEL[kind];
  }

  protected setTab(tab: Tab) {
    this.tab.set(tab);
    this.limit.set(PAGE);
  }

  protected searchPeople(e: Event) {
    this.peopleQuery.set((e.target as HTMLInputElement).value);
    this.limit.set(PAGE);
  }

  // Name, UPI IDs and narrations are searched by the API, once typing stops. An older answer never replaces a newer one.
  protected searchPayees(e: Event) {
    const text = (e.target as HTMLInputElement).value;
    this.payeeQuery.set(text);
    this.limit.set(PAGE);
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

  protected more() {
    this.limit.update((n) => n + PAGE);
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
    this.dialogs.open<boolean>(AddPerson, { ...FRAME_CONFIG, restoreFocus: opener });
  }

  protected linkPayees(p: Party) {
    const data: AddPersonData = { person: p };
    const opener = this.host.nativeElement.querySelector<HTMLElement>(`[data-open="${p.id}"]`);
    this.dialogs.open<boolean>(AddPerson, { ...FRAME_CONFIG, data, restoreFocus: opener ?? true });
  }

  protected nameMatches(p: Party) {
    const data: NameMatchesData = { person: p };
    const opener = this.host.nativeElement.querySelector<HTMLElement>(`[data-open="${p.id}"]`);
    this.dialogs.open<boolean>(NameMatches, { ...FRAME_CONFIG, data, restoreFocus: opener ?? true });
  }

  protected rename(p: Party) {
    const data: RenamePartyData = { party: p };
    this.dialogs.open<boolean>(RenameParty, this.options(data, p.id));
  }

  protected merge(p: Party) {
    // A person is only merged into another person; anyone else may be merged into any party but you.
    const candidates = this.others().filter((c) => c.id !== p.id && (p.kind !== 'person' || c.kind === 'person'));
    const data: MergePartyData = {
      party: p,
      candidates,
      noTarget: 'There is no other person to merge into. Add the person first.',
      kindLabel: (k) => KIND_LABEL[k],
      opener: this.host.nativeElement.querySelector<HTMLElement>(`[data-open="${p.id}"]`) ?? undefined,
    };
    this.dialogs.open<boolean>(MergeParty, this.options(data, p.id));
  }

  protected review(o: Offer, opener: HTMLElement) {
    const data: MergeReviewData = {
      source: o.source,
      target: o.target,
      title: this.offerTitle(o),
      why: this.offerWhy(o),
      kindLabel: (k) => KIND_LABEL[k],
      canKeepApart: true,
    };
    this.dialogs.open(MergeReview, { ...FRAME_CONFIG, data, restoreFocus: opener });
  }

  // "These two are not one business", straight from the card; Undo offers the pair again.
  protected offerTitle(o: Offer): string {
    const what = 'business_name' in o ? 'business' : NOUN[o.source.kind];
    return `“${o.source.name}” and “${o.target.name}” may be one ${what}`;
  }

  protected offerWhy(o: Offer): string {
    if ('business_name' in o) return `Both are old payees of ${o.business_name}.`;
    return o.level === 1
      ? 'The names are the same once case, spaces and titles are ignored.'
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
        this.bar.show(`Kept apart. “${o.source.name}” and “${o.target.name}” will not be offered again.`, {
          run: () =>
            this.svc.undoKeepApart(o.source.id, o.target.id).subscribe({
              next: () => this.bar.show(`Taken back. “${o.source.name}” and “${o.target.name}” may be offered again.`),
              error: (e: HttpErrorResponse) => this.bar.show(partyReason(e)),
            }),
        });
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
