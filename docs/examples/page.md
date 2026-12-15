# A successful lookup

```{diagram}
:alt: Session announces a move. ExplorePosition asks ExplorerSession for statistics. The request and reply pass through OpeningExplorer to Data and back. The result reaches the view model and table.
:numbered:
:width: 693

layer "App" across {
    explore = component "ExplorePosition"
    group "Sessions" down {
        session = component "Session"
        results = component "ExplorerSession"
    }
    port = port "OpeningExplorer"
}
layer "Presentation" {
    vm = component "ExplorerViewModel"
    table = component "ExplorerTableModel"
}
layer "Data" {
    adapter = component "LichessExplorerService"
}
vm under explore
adapter under port

session -> explore "Announces position change" notification
explore -> results "explore(position)"
results -> adapter "explore(position)" via port
adapter -> results "explored(position)" notification via port
results -> explore "resultReady(position)" notification
explore -> vm "Publishes current result" notification
vm -> table "Updates move table"
```

## A request and reply

```{diagram}
:alt: A sends a request to B and B sends the result back.
:unnumbered:

group "Exchange" across {
    a = component "A"
    group "Receiver" {
        b = component "B"
    }
}
a -> b "2: request"
b -> a "5: result"
```

Follow the two arrowheads in each exchange. In the lookup, steps 3 and 4\npass through the same port. In Exchange, both arrows cross the Receiver\nboundary. Use the keyboard to scroll a narrow figure.
